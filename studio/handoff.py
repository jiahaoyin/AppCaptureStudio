"""Publish approved inputs and verify LogoGen reads exactly that batch."""
import hashlib
import json
from urllib.parse import quote, urlencode
from urllib.request import urlopen,Request
from . import fusion
from .common import read


def publish(job,base,app_name,confirmed=""):
    delivery=base/'delivery';manifest=read(delivery/'manifest.json')
    if manifest['run']!=job['id']:raise ValueError('任务与交付文件不一致')
    result=fusion.owner_call(dict(operation='publish',app=app_name,path=str(delivery),confirmed=confirmed))
    if result["status"] == "conflict":
        return result
    with urlopen(Request(fusion.BASE+'/api/apps/refresh',data=b'',method='POST'),timeout=60) as response:
        if response.status!=200:raise ValueError('平台索引刷新失败')
    detail=fusion.get('/api/apps/'+quote(result['app'],safe=''))['app'];refs=detail['merged']['screenshots']
    expected={s['file'].split('/')[-1]:s['sha256'] for s in manifest['screenshots']}
    if set(expected)!={s['name'] for s in refs} or len(refs)!=len(expected):raise ValueError('平台索引的活动截图集与交付清单不一致')
    for shot in refs:
        with urlopen(fusion.BASE+'/api/assets/raw?'+urlencode({'rel':shot['rel']}),timeout=30) as f:
            digest=hashlib.sha256()
            for block in iter(lambda:f.read(1024*128),b''):digest.update(block)
        if expected[shot['name']]!=digest.hexdigest():raise ValueError('平台回读图片哈希不匹配')
    return {**result,'status':'verified','verified_images':len(refs),'source_dir':detail['source_dir']}
