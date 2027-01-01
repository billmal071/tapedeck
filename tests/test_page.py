"""Runs the real page in headless Chrome with a stand-in for the extension APIs."""
import base64, json, os, pathlib, re, shutil, subprocess, tempfile, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
CHROME = next((c for c in ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                           os.path.expandvars(r'%ProgramFiles%\Google\Chrome\Application\chrome.exe'),
                           shutil.which('google-chrome') or '') if os.path.exists(c)), None)

STUB = '''<script>
window.sent=[];window.notes=[];window.host={};window.stored={};window.allowed=false;window.answer=true;window.jar=[];
// As in Chrome: without the permission there is no chrome.cookies, and a site taken back gives an empty list, not an error.
window.sites=true;window.removed=[];
window.chrome={storage:{local:{get:(k,cb)=>setTimeout(()=>cb(stored)),set:o=>Object.assign(stored,o)}},
permissions:{contains:async()=>allowed&&sites,request:async p=>{window.asked=p;return allowed=sites=answer},remove:async()=>{allowed=false;return true},
onRemoved:{addListener:f=>removed.push(f)}},
get cookies(){return allowed?{getAll:async({domain})=>sites?jar.filter(c=>c.domain.endsWith(domain)):[]}:undefined},notifications:{create:o=>notes.push(o.message)},
runtime:{connectNative:()=>({onMessage:{addListener:f=>host.message=f},onDisconnect:{addListener:f=>host.drop=f},postMessage:m=>sent.push(m)})}};
</script>'''

# The page connects to the helper as it starts. Steps that ran before that would have their result overwritten.
STEPS = r'''<script>const begin=()=>host.message?setTimeout(steps,100):setTimeout(begin,20);begin();
function steps(){const r=[],ok=(n,c)=>r.push((c?'ok ':'FAIL ')+n),$=id=>document.getElementById(id);
const type=v=>{$('links').value=v;$('links').dispatchEvent(new Event('input'))};
const st=(id,o)=>host.message({type:'status',id,...o});
const wait=(ms=30)=>new Promise(f=>setTimeout(f,ms));
(async()=>{try{SCRIPT}catch(e){r.push('FAIL threw '+e.message)}
document.title='RESULT|'+r.join('|')})()}</script>'''


@unittest.skipUnless(CHROME, 'needs Google Chrome')
class PageTest(unittest.TestCase):
    def run_page(self, script, width=1280, before=''):
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(os.path.join(ROOT, 'extension'), d, dirs_exist_ok=True)
            with open(os.path.join(d, 'app.html'), encoding='utf-8') as f:
                page = f.read()
            page = page.replace('<script type="module"', STUB + f'<script>{before}</script><script type="module"')
            page = page.replace('</body>', STEPS.replace('SCRIPT', script) + '</body>')
            with open(os.path.join(d, 'test.html'), 'w', encoding='utf-8') as f:
                f.write(page)
            # On a Mac, Chrome runs from a copy of itself that another one starting or stopping can take away.
            dom = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--allow-file-access-from-files',
                                  '--disable-features=MacAppCodeSignClone', '--virtual-time-budget=10000',
                                  f'--window-size={width},900', '--dump-dom', pathlib.Path(d, 'test.html').as_uri()],
                                 capture_output=True, encoding='utf-8', timeout=60).stdout
        found = re.search(r'<title>RESULT\|([^<]*)', dom)
        self.assertTrue(found, 'page did not finish')
        results = found[1].split('|')
        self.assertFalse([x for x in results if not x.startswith('ok ')], results)

    def test_links_come_back_when_the_helper_dies(self):
        self.run_page('''
            type('https://x.com/a/status/1 https://x.com/b/status/2'); $('go').click();
            host.message({type:'ready',ytdlp:'y',ffmpeg:true,version:13}); st('1',{state:'saved',files:['/d/a.mp4']});
            host.drop();
            ok('unfinished link is back', $('links').value==='https://x.com/b/status/2');
            ok('download is enabled', !$('go').disabled);''')

    def test_typed_links_survive_a_reload(self):
        self.run_page('''type('https://x.com/a/status/1');
            ok('saved for the next load', sessionStorage.draft==='https://x.com/a/status/1');''')
        self.run_page('''ok('comes back', $('links').value==='https://x.com/a/status/9' && !$('go').disabled);''',
                      before="sessionStorage.draft='https://x.com/a/status/9';")

    def test_missing_helper_advice_does_not_ask_for_a_reload(self):
        self.run_page('''host.drop(); ok('no reload', !$('notice').textContent.includes('reload'));''')

    def test_old_helper_warning_is_not_replaced_by_a_skipped_note(self):
        self.run_page('''host.message({type:'ready',ytdlp:'y',ffmpeg:true});
            type('https://x.com/a/status/1 https://vimeo.com/1'); $('go').click();
            const t=$('notice').textContent; ok('both', t.includes('out of date') && t.includes('skipped'));''')

    def test_unfinished_links_join_what_is_being_typed(self):
        self.run_page('''type('https://x.com/a/status/1'); $('go').click();
            host.message({type:'ready',ytdlp:'y',ffmpeg:true,version:13}); type('https://x.com/b/status/2'); host.drop();
            ok('both', $('links').value.includes('/status/1') && $('links').value.includes('/status/2'));''')

    def test_a_reload_mid_download_keeps_the_unfinished_links(self):
        self.run_page('''type('https://x.com/a/status/1 https://x.com/b/status/2'); $('go').click();
            ok('both kept', sessionStorage.draft==='https://x.com/a/status/1\\nhttps://x.com/b/status/2');
            st('1',{state:'saved',files:['/d/a.mp4']}); ok('only unfinished', sessionStorage.draft==='https://x.com/b/status/2');
            st('2',{state:'saved',files:['/d/b.mp4']}); ok('nothing left', sessionStorage.draft==='');''')

    def test_links_handed_back_are_kept_for_a_reload(self):
        self.run_page('''type('https://x.com/a/status/1'); $('go').click(); host.drop();
            ok('draft matches box', sessionStorage.draft===$('links').value && $('links').value.includes('/status/1'));''')

    def test_the_cursor_stays_put_when_there_is_nothing_to_hand_back(self):
        self.run_page('''type('https://x.com/a/status/1 more'); $('links').setSelectionRange(3,3); host.drop();
            ok('cursor', $('links').selectionStart===3);''')

    def test_missing_tools_ask_for_a_reload(self):
        self.run_page('''host.message({type:'ready',ytdlp:null,ffmpeg:true,version:13});
            const t=$('notice').textContent; ok(t, t==='yt-dlp or ffmpeg is missing. Run the Tape Deck installer again, then reload this page.');''')

    def test_a_name_typed_for_a_link_is_sent(self):
        self.run_page('''type('https://x.com/a/status/1 https://x.com/b/status/2');
            const boxes=document.querySelectorAll('#names input');
            ok('one box per link', boxes.length===2 && boxes[0].labels.length===1);
            boxes[1].value='Goal replay'; boxes[1].dispatchEvent(new Event('input'));
            ok('survives more typing', (type($('links').value+' '), document.querySelectorAll('#names input')[1].value==='Goal replay'));
            $('go').click(); const items=sent.at(-1).items;
            ok('sent', items[1].name==='Goal replay' && !items[0].name); ok('boxes gone', !document.querySelector('#names input'));''')

    def test_a_saved_tape_plays_on_the_tv(self):
        self.run_page('''type('https://x.com/a/status/1'); $('go').click(); st('1',{state:'saved',files:['/d/My clip.mp4']});
            document.querySelector('li .watch').click();
            const ask=sent.at(-1); ok('asks by file name only', ask.type==='read' && ask.name==='My clip.mp4');
            host.message({type:'chunk',token:ask.token-1,data:btoa('old'),last:true}); ok('stale piece ignored', $('tv-video').hidden);
            host.message({type:'chunk',token:ask.token,data:btoa('ab'),last:false});
            host.message({type:'chunk',token:ask.token,data:btoa('cd'),last:true});
            ok('video shown', !$('tv-video').hidden && $('tv-video').src.startsWith('blob:'));
            $('clear').click(); ok('stops when its tape is cleared', $('tv-video').hidden);''')

    def test_a_tape_saved_on_windows_plays_on_the_tv(self):
        self.run_page(r'''type('https://x.com/a/status/1'); $('go').click(); st('1',{state:'saved',files:['C:\\Users\\a b\\My clip.mp4']});
            document.querySelector('li .watch').click(); ok(sent.at(-1).name, sent.at(-1).type==='read' && sent.at(-1).name==='My clip.mp4');''')

    def test_a_silent_video_in_the_best_quality_plays_on_the_tv(self):
        with open(os.path.join(ROOT, 'tests', 'silent.webm'), 'rb') as f:
            video = f.read()
        self.run_page('''type('https://youtu.be/aqz-KE-bpKQ'); $('go').click(); st('youtube:aqz-KE-bpKQ',{state:'saved',files:['/d/a.webm']});
            document.querySelector('li .watch').click(); const ask=sent.at(-1), video=$('tv-video'); ok('asked', ask.name==='a.webm');
            video.muted=true; // Chrome plays nothing with sound before a real click
            const over=new Promise(f=>video.onended=video.onerror=f); host.message({type:'chunk',token:ask.token,data:'%s',size:%d,last:true}); await over;
            ok('played to the end', video.ended && !video.error && video.videoWidth===64 && video.currentTime>0.9);''' % (base64.b64encode(video).decode(), len(video)))

    def test_the_tv_is_told_what_kind_of_file_it_gets(self):
        for name, kind in (('a.mp4', 'video/mp4'), ('a.webm', 'video/webm'), ('a.m4a', 'audio/mp4')):
            with self.subTest(name):
                self.run_page(self.WATCHING.replace('a.mp4', name) + '''piece(true);
                    const {type:kind}=await (await fetch($('tv-video').src)).blob(); ok(kind, kind==='%s');''' % kind)

    WATCHING = '''type('https://x.com/a/status/1'); $('go').click(); st('1',{state:'saved',files:['/d/a.mp4']});
            const button=document.querySelector('li .watch'); button.focus(); button.click(); const ask=sent.at(-1);
            const piece=(last,data='ab')=>host.message({type:'chunk',token:ask.token,data:btoa(data),size:8,last});'''

    def test_a_ready_tape_does_not_take_the_keyboard(self):
        self.run_page(self.WATCHING + '''$('links').focus(); piece(true);
            ok('typing is not interrupted', document.activeElement===$('links') && !$('tv-video').hidden);''')
        self.run_page(self.WATCHING + '''piece(true);
            ok('otherwise the player gets it', document.activeElement===$('tv-video'));''')

    def test_the_tv_shows_a_tape_loading(self):
        self.run_page(self.WATCHING + '''ok('loading', $('osd-mode').textContent.includes('LOADING'));
            piece(false); ok('how far', $('osd-value').textContent==='25%');
            ok('said aloud', $('announce').textContent.includes('Loading'));
            piece(true); ok('done', !$('osd-mode').textContent.includes('LOADING'));''')

    def test_a_tape_that_cannot_play_stops_loading(self):
        self.run_page(self.WATCHING + '''host.message({type:'notice',token:ask.token-1,error:'old'});
            ok('old news ignored', $('notice').textContent!=='old');
            host.message({type:'notice',token:ask.token,error:'gone'});
            ok('explained', $('notice').textContent==='gone' && !$('osd-mode').textContent.includes('LOADING'));''')
        self.run_page(self.WATCHING + '''host.drop(); ok('helper died', !$('osd-mode').textContent.includes('LOADING'));''')

    def test_clearing_a_loading_tape_tells_the_helper(self):
        self.run_page(self.WATCHING + '''$('clear').click(); ok('stop sent', sent.at(-1).type==='stop');''')

    TWO = '''type('https://x.com/a/status/1'); $('go').click(); st('1',{state:'saved',files:['/d/a.mp4','/d/b.mp4']});
            const button=document.querySelector('li .watch'), video=$('tv-video'); button.focus(); button.click();
            const piece=(last)=>host.message({type:'chunk',token:sent.findLast(m=>m.type==='read').token,data:btoa('ab'),size:8,last});
            const end=()=>video.dispatchEvent(new Event('ended')); const mode=()=>$('osd-mode').textContent; piece(true);'''

    def test_the_second_video_shows_that_it_is_loading(self):
        self.run_page(self.TWO + '''end(); piece(false); const z=e=>Number(getComputedStyle(e).zIndex);
            ok('asked', sent.at(-1).name==='b.mp4'); ok('loading', mode().includes('LOADING') && $('osd-value').textContent==='25%');
            ok('on top of the first video', z(document.querySelector('.osd')) > z(video));
            ok('said aloud', $('announce').textContent.includes('2 of 2'));
            piece(true); ok('then below', z(document.querySelector('.osd')) < z(video));''')

    def test_focus_is_kept_when_the_second_video_cannot_play(self):
        self.run_page(self.TWO + '''ok('player has focus', document.activeElement===video); end();
            host.message({type:'notice',token:sent.at(-1).token,error:'gone'});
            ok('back on the tape', document.activeElement===button);''')

    def test_the_tv_moves_on_after_a_video_ends(self):
        start = self.TWO + "end(); piece(true); const next=()=>{type('https://x.com/b/status/2'); $('go').click(); st('2',{state:'downloading',percent:5});};"
        self.run_page(start + '''end(); next(); ok('recording', mode().includes('REC') && video.hidden);''')
        self.run_page(start + '''next(); ok('not interrupted', !video.hidden); ok('still marked', !!document.querySelector('li.picked'));
            video.focus(); end(); ok('recording', mode().includes('REC') && video.hidden); ok('focus', document.activeElement===button);''')
        self.run_page(start + '''end(); video.dispatchEvent(new Event('play')); next(); ok('replay is not interrupted', !video.hidden);''')

    def test_trying_again_moves_the_tv_on_from_a_finished_video(self):
        self.run_page(self.TWO + '''end(); piece(true); end(); type('https://x.com/b/status/2'); $('go').click();
            st('2',{state:'failed',error:'x'}); button.click(); piece(true); end(); piece(true); end();
            document.querySelector('li.failed .retry').click(); st('2',{state:'downloading',percent:5});
            ok('recording', mode().includes('REC') && video.hidden);''')

    def test_watching_waits_for_an_up_to_date_helper(self):
        self.run_page('''host.message({type:'ready',version:4,ytdlp:'y',ffmpeg:true}); type('https://x.com/a/status/1'); $('go').click();
            st('1',{state:'saved',files:['/d/a.mp4']}); document.querySelector('li .watch').click();
            ok('not asked', !sent.some(m=>m.type==='read')); ok('not loading', !$('osd-mode').textContent.includes('LOADING'));
            ok('told why', $('notice').textContent.includes('out of date'));''')

    def test_the_cursor_returns_to_the_links_after_enter_in_a_name_box(self):
        self.run_page('''type('https://x.com/a/status/1'); const input=document.querySelector('#names input'); input.focus();
            input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
            ok('sent', sent.at(-1).type==='download'); ok('focus', document.activeElement===$('links'));''')

    def test_tiktok_and_instagram_links_are_sent(self):
        self.run_page('''type('https://vm.tiktok.com/ZMabc/ https://www.instagram.com/reel/CDU/?igsh=1 https://vimeo.com/1');
            ok('others counted', $('notice').textContent.includes('1 link skipped') && $('notice').textContent.includes('TikTok'));
            const labels=[...document.querySelectorAll('#names label')].map(l=>l.textContent);
            ok(labels.join(), labels.join()==='Name 1, TikTok video,Name 2, Instagram reel');
            $('go').click(); ok('sent', sent.at(-1).items.map(i=>i.id).join()==='tiktok:ZMabc,instagram:CDU');
            ok('card', document.querySelector('.who').textContent==='TikTok video');''')

    def test_links_to_something_other_than_a_video_say_so(self):
        self.run_page('''const notice=()=>$('notice').textContent;
            type('https://www.instagram.com/share/reel/Abc'); ok('alone '+notice(), notice().includes('share link') && notice().includes('not a video'));
            type('https://www.tiktok.com/@a/photo/12 https://x.com/a/status/1'); ok('mixed '+notice(), notice().startsWith('1 link skipped') && notice().includes('photos'));
            $('go').click(); ok('after sending '+notice(), notice().includes('photos'));
            type('https://www.youtube.com/@Blender'); ok('channel '+notice(), notice().includes('not a video') && notice().includes('Channels'));
            type('https://vimeo.com/1'); ok('other site '+notice(), notice().includes('YouTube, X, TikTok or Instagram') && !notice().includes('share'));''')

    def test_the_login_is_asked_for_once_and_sent_only_for_the_sites_in_use(self):
        self.run_page('''jar=[{domain:'.x.com',name:'a',value:'1'},{domain:'.tiktok.com',name:'b',value:'2'},{domain:'.twitter.com',name:'c',value:'3'}];
            $('cookies').click(); await wait(); ok('on', $('cookies').checked && stored.useCookies===true);
            ok('asks for the login of these sites only', asked.permissions.join()==='cookies' && asked.origins.join()==='*://*.x.com/*,*://*.twitter.com/*,*://*.tiktok.com/*,*://*.instagram.com/*');
            type('https://x.com/a/status/1'); $('go').click(); await wait();
            const m=sent.filter(x=>x.type==='download').at(-1); ok(JSON.stringify(m.cookies), m.cookies.map(c=>c.name).join()==='a,c');
            $('cookies').click(); await wait(); ok('given back', !allowed && stored.useCookies===false);
            type('https://x.com/a/status/2'); $('go').click(); await wait(); ok('not sent when off', !('cookies' in sent.at(-1)) || sent.at(-1).cookies===undefined);''')

    def test_youtube_never_gets_a_login(self):
        self.run_page('''jar=[{domain:'.youtube.com',name:'y',value:'1'},{domain:'.google.com',name:'g',value:'1'},{domain:'.x.com',name:'a',value:'1'}];
            $('cookies').click(); await wait(); ok('not asked for', !asked.origins.join().includes('youtu') && !asked.origins.join().includes('google'));
            type('https://youtu.be/aqz-KE-bpKQ'); $('go').click(); await wait(); ok('none sent', sent.at(-1).type==='download' && sent.at(-1).cookies.length===0);
            type('https://youtu.be/aqz-KE-bpK2 https://x.com/a/status/1'); $('go').click(); await wait(); ok('only the other one', sent.at(-1).cookies.map(c=>c.name).join()==='a');
            ok('said', document.querySelector('.login small').textContent.includes('YouTube'));''')

    def test_best_quality_is_off_until_it_is_asked_for_and_then_remembered(self):
        self.run_page('''await wait(); ok('off', !$('best').checked); type('https://youtu.be/aqz-KE-bpKQ'); $('go').click(); ok('standard', sent.at(-1).type==='download' && !sent.at(-1).best);
            st('youtube:aqz-KE-bpKQ',{state:'saved',files:['/d/a.mp4']}); $('best').click(); ok('remembered', stored.best===true);
            type('https://youtu.be/aqz-KE-bpKQ'); ok('can be saved again', !$('go').disabled); $('go').click(); ok('best', sent.at(-1).best===true);
            st('youtube:aqz-KE-bpKQ',{state:'failed',error:'x'}); $('best').click(); ok('forgotten', stored.best===false);
            document.querySelector('.retry').click(); ok('a retry goes by the switch', sent.at(-1).type==='download' && !sent.at(-1).best);''')
        self.run_page('''await wait(); ok('on', $('best').checked); $('cookies').click(); await wait(); type('https://youtu.be/aqz-KE-bpKQ'); $('go').click(); await wait();
            ok('with a login too', sent.at(-1).best===true && !!sent.at(-1).cookies);''', before='stored.best=true;')

    def test_saying_no_to_the_login_leaves_it_off(self):
        self.run_page('''answer=false; $('cookies').click(); await wait();
            ok('off', !$('cookies').checked && !stored.useCookies); ok($('notice').textContent, $('notice').textContent.includes('stays off'));''')

    def test_a_login_chrome_no_longer_allows_is_shown_as_off(self):
        self.run_page('''await wait(); ok('off', !$('cookies').checked);''', before='stored.useCookies=true;')
        self.run_page('''await wait(); ok('on', $('cookies').checked); allowed=false;
            type('https://x.com/a/status/1'); $('go').click(); await wait();
            ok('still sent', sent.at(-1).type==='download' && !sent.at(-1).cookies); ok('now off', !$('cookies').checked && $('notice').textContent.includes('switched off'));''', before='stored.useCookies=true;allowed=true;')

    def test_a_login_taken_back_in_chromes_settings_is_switched_off_and_said_so(self):
        self.run_page('''await wait(); ok('on', $('cookies').checked); sites=false;
            type('https://x.com/a/status/1'); $('go').click(); await wait();
            ok('still sent', sent.at(-1).type==='download' && !sent.at(-1).cookies); ok('now off', !$('cookies').checked && !stored.useCookies && $('notice').textContent.includes('switched off'));
            ok('the rest is given back', !allowed);''', before='stored.useCookies=true;allowed=true;')
        self.run_page('''await wait(); ok('off', !$('cookies').checked && !stored.useCookies); ok('given back', !allowed);
            const t=()=>$('notice').textContent; host.message({type:'ready',ytdlp:null,ffmpeg:true,version:13});
            ok('still said once the helper answers: '+t(), t().includes('switched off') && t().includes('installer'));
            type('https://x.com/a/status/1'); ok('and while typing: '+t(), t().includes('switched off'));
            host.drop(); ok('and when the helper stops: '+t(), t().includes('switched off'));
            $('go').click(); await wait(); ok('until the next download: '+t(), !t().includes('switched off'));''', before='stored.useCookies=true;allowed=true;sites=false;')

    def test_skipped_links_are_still_mentioned_when_the_helper_starts_again(self):
        self.run_page('''host.message({type:'ready',ytdlp:'y',ffmpeg:true,version:13}); host.drop();
            type('https://x.com/a/status/1 https://example.com/b'); $('go').click(); host.message({type:'ready',ytdlp:'y',ffmpeg:true,version:13});
            ok($('notice').textContent, $('notice').textContent.startsWith('1 link skipped'));''')

    def test_typing_does_not_repeat_a_notice_to_screen_readers(self):
        self.run_page('''let said=0; new MutationObserver(()=>said++).observe($('notice'),{childList:true,characterData:true,subtree:true});
            host.message({type:'ready',ytdlp:null,ffmpeg:true,version:13}); await wait(); ok('said once: '+said, said===1);
            for (const v of ['h','ht','htt','']) { type(v); await wait(5); } said=0;
            const link='https://x.com/a/status/1'; for (let i=20;i<=link.length;i++) { type(link.slice(0,i)); await wait(5); }
            type(link+' '); await wait(5); type(link+'  '); await wait(5); ok('quiet while the words stay the same: '+said, said<=2);''')

    def test_a_second_no_is_said_again(self):
        self.run_page('''answer=false; $('cookies').click(); await wait(); ok('said', $('notice').textContent.includes('stays off'));
            let said=0; new MutationObserver(()=>said+=$('notice').textContent.includes('stays off')).observe($('notice'),{childList:true});
            $('cookies').click(); await wait(); ok('again', said===1);''')

    def test_a_note_about_links_goes_when_links_are_handed_back(self):
        self.run_page('''host.message({type:'ready',ytdlp:'y',ffmpeg:true,version:13}); type('https://x.com/a/status/1'); $('go').click(); st('1',{state:'downloading',percent:5});
            type('hello'); ok('said', $('notice').textContent.startsWith('No video links')); host.drop(); host.message({type:'ready',ytdlp:'y',ffmpeg:true,version:13});
            ok('links are back: '+$('links').value, $('links').value.includes('status/1')); ok('gone: '+$('notice').textContent, !$('notice').textContent.includes('No video links'));''')

    def test_switching_the_login_off_in_another_tab_shows_here(self):
        self.run_page('''await wait(); allowed=false; removed.forEach(f=>f()); await wait();
            ok('off', !$('cookies').checked && $('notice').textContent.includes('switched off'));''', before='stored.useCookies=true;allowed=true;')
        self.run_page('''await wait(); $('cookies').click(); removed.forEach(f=>f()); await wait();
            ok('nothing to say about your own click', $('notice').textContent==='');''', before='stored.useCookies=true;allowed=true;')
        self.run_page('''await wait(); removed.forEach(f=>f()); await wait();
            ok('on again by the time Chrome tells us', $('cookies').checked && allowed && $('notice').textContent==='');''', before='stored.useCookies=true;allowed=true;')

    def test_what_is_said_about_the_login_stays_true(self):
        self.run_page('''host.message({type:'ready',ytdlp:null,ffmpeg:true,version:13}); const t=()=>$('notice').textContent;
            answer=false; $('cookies').click(); await wait(); ok('no: '+t(), t().includes('stays off') && t().includes('installer'));
            answer=true; $('cookies').click(); await wait(); ok('yes: '+t(), $('cookies').checked && !t().includes('stays off') && t().includes('installer'));''')

    def test_the_manifest_allows_what_the_page_asks_for(self):
        with open(os.path.join(ROOT, 'extension', 'manifest.json'), encoding='utf-8') as f:
            manifest = json.load(f)
        self.run_page('''$('cookies').click(); await wait(); ok('same', JSON.stringify([asked.permissions,asked.origins])===JSON.stringify(%s));'''
                      % json.dumps([manifest['optional_permissions'], manifest['optional_host_permissions']]))

    def test_cards_that_look_the_same_sound_different(self):
        self.run_page('''type('https://www.instagram.com/reel/A https://www.instagram.com/reel/B https://x.com/ab/status/1'); $('go').click();
            const heard=()=>[...document.querySelectorAll('.thumb')].map(b=>b.getAttribute('aria-label')).join();
            ok(heard(), heard()==='Show Instagram reel 1 on the TV,Show Instagram reel 2 on the TV,Show @ab on the TV');
            st('instagram:B',{state:'failed',error:'x'}); ok($('announce').textContent, $('announce').textContent==='Instagram reel 2: x');
            ok('retry', document.querySelector('li.failed .retry').getAttribute('aria-label')==='Try Instagram reel 2 again');
            st('instagram:A',{state:'saved',files:['/d/a.mp4'],info:{uploader:'Ann'}}); st('1',{state:'saved',files:['/d/b.mp4'],info:{uploader:'Ann'}});
            ok('links', [...document.querySelectorAll('.who')].map(a=>a.getAttribute('aria-label')).join()==='Ann 1,Instagram reel,Ann 2');
            document.querySelectorAll('li.saved .watch')[1].click(); ok($('announce').textContent, $('announce').textContent==='Loading Ann 2');''')

    def test_a_picture_that_no_longer_loads_is_hidden(self):
        self.run_page('''const url='https://pbs.twimg.com/gone.jpg'; type('https://x.com/a/status/1'); $('go').click();
            st('1',{state:'saved',files:['/d/a.mp4'],info:{uploader:'A',thumbnail:url}}); const img=document.querySelector('.thumb img');
            ok('shown', !img.hidden && !$('tv-picture').hidden); img.dispatchEvent(new Event('error'));
            st('1',{state:'saved',files:['/d/a.mp4']}); ok('hidden', img.hidden && $('tv-picture').hidden);''',
            before="Object.defineProperty(HTMLImageElement.prototype,'src',{set(v){this.dataset.src=v}});")  # nothing is fetched

    def test_adding_a_link_does_not_stop_the_video(self):
        self.run_page(self.WATCHING + '''piece(true); type('https://x.com/b/status/2'); $('go').click();
            ok('still playing', !$('tv-video').hidden && !!$('tv-video').src);''')

    def test_a_name_box_keeps_focus_when_links_come_back(self):
        self.run_page('''type('https://x.com/a/status/1'); $('go').click();
            host.message({type:'ready',ytdlp:'y',ffmpeg:true,version:13}); type('https://x.com/b/status/2');
            const input=document.querySelector('#names input'); input.focus(); input.value='half ty'; input.dispatchEvent(new Event('input'));
            host.drop(); ok('two boxes', document.querySelectorAll('#names input').length===2);
            ok('still typing', document.activeElement===input && input.value==='half ty');''')

    def test_name_boxes_for_one_account_can_be_told_apart(self):
        self.run_page('''type('https://x.com/a/status/1 https://x.com/a/status/2');
            const [one,two]=[...document.querySelectorAll('#names label')].map(l=>l.textContent);
            ok(one+' / '+two, one!==two && one.includes('@a'));
            type('https://x.com/a/status/2'); ok('renumbered', document.querySelector('#names label').textContent===one);''')

    def test_missing_helper_notice_survives_typing(self):
        self.run_page('''host.drop(); type('https://x.com/a/status/1');
            ok('notice stays', $('notice').textContent.includes('Run the Tape Deck installer'));''')

    def test_an_old_helper_is_pointed_out(self):
        self.run_page('''host.message({type:'ready',ytdlp:'y',ffmpeg:true});
            ok('says out of date', $('notice').textContent==='The helper is out of date. Run the Tape Deck installer again, then reload this page.');''')

    def test_clearing_during_a_batch_keeps_the_count_right(self):
        self.run_page('''
            type('https://x.com/a/status/1 https://x.com/b/status/2'); $('go').click();
            st('1',{state:'saved',files:['/d/a.mp4']}); $('clear').click(); st('2',{state:'failed',error:'x'});
            ok('counts both', notes.join()==='1 video saved, 1 failed');''')

    def test_a_helper_notice_is_shown(self):
        self.run_page('''host.message({type:'notice',error:'Could not open the videos folder'});
            ok('shown', $('notice').textContent==='Could not open the videos folder');''')

    def test_fits_a_narrow_window(self):
        # headless Chrome will not go below 500px, so narrow the document itself
        self.run_page('''document.documentElement.style.width='320px';
            type('https://x.com/a/status/1'); $('go').click();
            const wide=[...document.querySelectorAll('body *:not(.sr):not(.rows)')].filter(e=>e.getBoundingClientRect().right>321);
            ok('nothing sticks out: '+wide.map(e=>e.tagName+'.'+e.className+'#'+e.id+' '+(e.parentElement.className||e.parentElement.tagName)+' '+Math.round(e.getBoundingClientRect().right)).slice(0,4), !wide.length);''')


if __name__ == '__main__':
    unittest.main()
