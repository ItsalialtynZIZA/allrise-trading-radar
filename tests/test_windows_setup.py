import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import windows_setup as w
import local_monitor as monitor

SID='S-1-5-21-100-200-300-1001'
class WindowsSetupTests(unittest.TestCase):
    def test_task_has_limited_interactive_principal(self):
        root=Path('C:/Users/Example User/AppData/Local/ALLRISE/TradingRadar')
        xml=w.parse_xml(w.task_xml(SID,Path(sys.executable).resolve(),root))
        ns={'t':w.NS}
        self.assertEqual(xml.findtext('t:Principals/t:Principal/t:LogonType',namespaces=ns),'InteractiveToken')
        self.assertEqual(xml.findtext('t:Principals/t:Principal/t:RunLevel',namespaces=ns),'LeastPrivilege')
        self.assertEqual(xml.findtext('t:Triggers/t:LogonTrigger/t:UserId',namespaces=ns),SID)
        self.assertEqual(xml.findtext('t:Settings/t:RestartOnFailure/t:Count',namespaces=ns),'3')
        self.assertEqual(xml.findtext('t:Settings/t:ExecutionTimeLimit',namespaces=ns),'PT0S')
        self.assertEqual(xml.findtext('t:Settings/t:MultipleInstancesPolicy',namespaces=ns),'IgnoreNew')
        self.assertEqual(xml.findtext('t:Settings/t:WakeToRun',namespaces=ns),'false')
        self.assertEqual(xml.findtext('t:Actions/t:Exec/t:Arguments',namespaces=ns),w.task_arguments(root))
    def test_paths_xml_escaped(self):
        path=Path('C:/Example & Test/Пример')
        raw=w.task_xml(SID,Path(sys.executable).resolve(),path)
        self.assertTrue(w.is_ours(raw,SID,path))
        self.assertFalse(w.is_ours(raw,SID,Path('C:/Other')))
        self.assertFalse(w.is_ours(raw,'S-1-5-21-999-1000-1001-1002',path))
    def test_reject_modified_task(self):
        root=Path('C:/Example')
        xml=w.parse_xml(w.task_xml(SID,Path(sys.executable).resolve(),root))
        ns={'t':w.NS}
        xml.find('t:Actions/t:Exec/t:Command',ns).text='C:/Windows/System32/cmd.exe'
        self.assertFalse(w.is_ours(ET.tostring(xml,encoding='utf-16'),SID,root))
    def test_bad_sid(self):
        with self.assertRaises(ValueError):
            w.task_xml('SYSTEM',Path(sys.executable),'test')
    def test_unknown_install_directory(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/'other.txt').write_text('do not overwrite')
            with self.assertRaises(RuntimeError):w.copy_install(root,SID)
            self.assertEqual((root/'other.txt').read_text(),'do not overwrite')
    def test_copy_installs_only_allowlist(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'allrise'
            w.copy_install(root,SID)
            copied={str(p.relative_to(root)).replace('\\','/') for p in root.rglob('*') if p.is_file()}
            self.assertEqual(copied,set(w.FILES)|{'.allrise-install.json'})
            w.copy_install(root,SID) # same owner can reinstall
    def test_unexpected_worker_failure_is_supervised(self):
        with tempfile.TemporaryDirectory() as td:
            m=monitor.Monitor(['BTCUSDT'],Path(td)/'monitor.json')
            with patch.object(m,'run_once',side_effect=RuntimeError('test only')):
                with self.assertLogs('allrise.monitor',level='ERROR'):
                    m.run()
            self.assertTrue(m.failed.is_set())
    def test_deliberate_restriction_is_not_a_crash(self):
        with tempfile.TemporaryDirectory() as td:
            m=monitor.Monitor(['BTCUSDT'],Path(td)/'monitor.json')
            state={**monitor.initial(['BTCUSDT']),'status':'restricted'}
            with patch.object(m,'run_once',return_value=(state,0)):
                m.run()
            self.assertFalse(m.failed.is_set())

@unittest.skipUnless(os.name=='nt' and os.environ.get('ALLRISE_WINDOWS_SMOKE')=='1','Windows scheduler smoke only')
class WindowsSchedulerSmoke(unittest.TestCase):
    def test_register_run_and_cleanup_offline_task(self):
        # Uses real Task Scheduler on the disposable Windows CI machine.
        # The task only writes a local marker; never contacts Binance.
        import uuid
        sid=w.current_sid()
        name='ALLRISE CI smoke '+uuid.uuid4().hex
        with tempfile.TemporaryDirectory(prefix='ALLRISE spaces ') as td:
            root=Path(td);(root/'scripts').mkdir()
            marker=root/'ran.txt'
            (root/'scripts'/'local_monitor.py').write_text(
                'from pathlib import Path\nPath('+repr(str(marker))+').write_text("ok")\n',encoding='utf-8')
            try:
                w.register(name,sid,root,Path(sys.executable).resolve())
                result=w.query(name)
                self.assertEqual(result.returncode,0)
                self.assertTrue(w.is_ours(result.stdout,sid,root))
                w.run_tool('schtasks.exe',['/Run','/TN',name])
                for _ in range(45):
                    if marker.exists():break
                    time.sleep(1)
                self.assertTrue(marker.exists(),'Windows task did not execute in the CI user session')
                self.assertEqual(marker.read_text(),'ok')
            finally:
                if w.query(name).returncode==0:
                    w.run_tool('schtasks.exe',['/End','/TN',name],check=False)
                    w.run_tool('schtasks.exe',['/Delete','/TN',name,'/F'])
if __name__=='__main__':unittest.main()
