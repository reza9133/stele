import json,time,subprocess,glob,threading,functools,http.server as H
from playwright.sync_api import sync_playwright
class Q(H.SimpleHTTPRequestHandler):
    def log_message(self,*a):pass
s=H.ThreadingHTTPServer(('127.0.0.1',8765),functools.partial(Q,directory='dist'));threading.Thread(target=s.serve_forever,daemon=True).start()
MOCK="""let c=sessionStorage.c||'0x1';const p={on(){},removeListener(){},async request({method}){if(method.includes('ccounts'))return['0x1111111111111111111111111111111111112222'];if(method=='eth_chainId')return c;if(method=='wallet_switchEthereumChain')c=sessionStorage.c='0xf22f';return null}};
addEventListener('eip6963:requestProvider',()=>dispatchEvent(new CustomEvent('eip6963:announceProvider',{detail:{info:{rdns:'demo',name:'Demo Wallet',icon:'assets/logo.svg'},provider:p}})))"""
chapters=[]
with sync_playwright() as pw:
    b=pw.chromium.launch();x=b.new_context(viewport={'width':1280,'height':720},record_video_dir='/tmp/rec',record_video_size={'width':1280,'height':720})
    x.route('**/studio.genlayer.com/**',lambda r:None);x.add_init_script(MOCK);g=x.new_page();t0=time.time()
    def say(text,wait=3.5):
        g.evaluate("t=>{let e=document.getElementById('cap');if(!e){e=document.createElement('div');e.id='cap';e.style.cssText='position:fixed;bottom:18px;left:10%;right:10%;background:#172033ee;color:#fff;padding:14px;text-align:center;font-size:22px;z-index:99';document.body.append(e)}e.textContent=t}",text);g.wait_for_timeout(int(wait*1000))
    def go(page,name):
        chapters.append([round(time.time()-t0,1),name]);g.goto('http://127.0.0.1:8765/'+page);g.wait_for_timeout(600)
    def scroll(n):
        for _ in range(n):g.mouse.wheel(0,260);g.wait_for_timeout(700)
    go('index.html','Overview');say('Stele is a charter court. Final rulings become precedent.',5);scroll(3);say('Every case follows the same path, from charter to precedent.')
    go('index.html','Connect wallet');say('Press Connect wallet to see every installed wallet (EIP-6963).',2.5);g.click('#on');say('Pick your wallet. Here it is a demonstration wallet.',3);g.evaluate("sessionStorage.c='0x1'")
    g.click('dialog [data-i="0"]');say('Connecting switches you to Studionet. Disconnect is always in the header.',4);g.click('#off');say('Disconnected. Connect again whenever you like.',3);g.click('#on');g.click('dialog [data-i="0"]')
    go('act.html?m=deposit_credit','Deposit');say('Bonds come from credit, so deposit GEN first.',2);g.type('[name=value]','0.01',delay=120);say('Press Deposit credit and confirm in your wallet.')
    go('act.html?m=create_charter','Create charter');say('Founders write a title, preamble and 3 to 12 articles.',2);g.type('[name=charter_id]','guild-01',delay=60);g.type('[name=t]','Builders Guild Charter',delay=40);g.type('[name=a]','Credit every contributor.\nDo not publish private messages.\nDeliver agreed work on time.',delay=15);scroll(4);say('Set bonds, time windows and strike limits, then run Review charter.')
    go('act.html?m=file_case','File a case');say('A petitioner names the respondent, up to 3 articles and the facts.');scroll(3);say('The respondent replies. Then request a ruling, appeal if needed, and finalize.',4.5)
    go('charters.html','Browse records');say('Charters, cases, precedents and standing load live from Studionet.',4)
    go('docs.html','Documentation');say('The docs cover every rule, method and limit.',2.5);scroll(8);say('Contract, GitHub and X links are in the footer.')
    x.close();b.close()
s.shutdown()
subprocess.run(['ffmpeg','-y','-loglevel','error','-i',glob.glob('/tmp/rec/*.webm')[0],'-c:v','libx264','-crf','27','-r','25','-g','25','-pix_fmt','yuv420p','-movflags','+faststart','public/assets/demo.mp4'],check=True)
json.dump(chapters,open('public/assets/chapters.json','w'))
