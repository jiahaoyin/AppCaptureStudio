from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image
from studio import avd, fusion, server
from studio.seeding import materialize


class ProducerSettingsTests(TestCase):
    def test_whitepack_sync_uses_task_id_and_does_not_enqueue_twice(self):
        task_id = "a" * 32
        snapshot = {"built_at":"2026-12-01 16:00:00","stale":True}
        with patch.object(fusion,"_whitepack_sync_task",None), \
             patch.object(fusion,"_whitepack_sync_started",0), \
             patch.object(fusion.time,"monotonic",return_value=30), \
             patch.object(fusion,"urlopen",return_value=BytesIO(
                 f'{{"task":{{"id":"{task_id}","state":"queued"}}}}'.encode()
             )) as submit, patch.object(fusion,"get",return_value={"state":"running"}) as get:
            self.assertEqual(fusion.refresh_whitepack_if_needed(snapshot),"正在同步飞书")
            self.assertEqual(fusion.refresh_whitepack_if_needed(snapshot,requested=True),"正在同步飞书")
            submit.assert_called_once()
            get.assert_called_once_with(f"/api/platform/tasks/{task_id}")

    def test_image_routing_and_reuse(self):
        def generate(request):
            self.assertEqual((request['provider'],request['model']),('openai_images','test-image'))
            Image.new('RGB',(24,24),'blue').save(request['out'])
            return {'provider':'openai_images','model':'test-image','size':'24x24'}
        with TemporaryDirectory() as tmp,patch.object(fusion,'owner_call',side_effect=generate) as call:
            root=Path(tmp);route=dict(provider='openai_images',model='test-image',ready=True)
            plan={'resources':[dict(kind='illustration',name='source.png',text='A blue original image',delivery='gallery')]}
            result=materialize(plan,root,'abc',root/'out',route)
            self.assertEqual(result['gallery'],['source.png']); self.assertEqual(result['manifest']['images'][0]['sha256'],result['media']['source.png'])
            self.assertEqual(materialize(plan,root,'abc',root/'out',route),result);call.assert_called_once()

    def test_live_avd_reused_without_another_launch(self):
        device={'state':'device','serial':'emulator-5560'}
        with patch.object(avd,'executable'),patch.object(avd,'saved_names',return_value=['Pixel']),patch.object(avd,'devices',return_value=[device]),patch.object(avd,'running',return_value={'Pixel':[device['serial']]}),patch.object(avd,'booted',return_value=True),patch.object(avd.subprocess,'Popen') as spawn:
            self.assertEqual(avd.ensure('Pixel'),device['serial']);spawn.assert_not_called()

    def test_unknown_or_ambiguous_avd_never_uses_usb(self):
        with patch.object(avd,'executable'),patch.object(avd,'saved_names',return_value=['Pixel']),patch.object(avd,'devices',return_value=[{'serial':'usb','state':'device'}]),patch.object(avd,'running',return_value={'Pixel':['emulator-5554','emulator-5556']}),patch.object(avd.subprocess,'Popen') as spawn:
            for name in ['Unknown','Pixel']:
                with self.assertRaises(ValueError): avd.ensure(name)
            spawn.assert_not_called()

    def test_whitepack_membership_readback(self):
        members={}
        def owner(action,payload):
            if action=='list':return {'batches':[dict(name=n,apps=sorted(v),count=len(v)) for n,v in members.items()]}
            if action=='create':members[payload['name']]=set(payload['apps'])
            elif action=='add':members[payload['name']].update(payload['apps'])
            elif action=='remove':members[payload['name']].difference_update(payload['apps'])
            return {}
        rows=[dict(app_name='Sample App',feishu_record_id='aa',feishu_duplicate_count=1),dict(app_name='Other',feishu_record_id='bb',feishu_duplicate_count=1)]
        with patch.object(fusion,'_snapshot',None),patch.object(fusion,'_expires',0),patch.object(fusion,'batch_action',side_effect=owner),patch.object(fusion,'get',return_value={'rows':rows}):
            self.assertEqual(server.manage_batch('create','本周',['aa'])['batch']['count'],1)
            self.assertEqual(server.manage_batch('add','本周',['bb'])['batch']['count'],2)
            self.assertEqual(server.manage_batch('remove','本周',['aa'])['batch']['apps'],['Other'])
            self.assertEqual(fusion.catalog()['rows'][0]['batches'],[])
            with self.assertRaises(ValueError):server.manage_batch('add','本周',[])
