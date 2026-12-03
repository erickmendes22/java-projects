package com.agentdesk.mobile;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import android.os.SystemClock;
import android.webkit.WebView;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;
@RunWith(AndroidJUnit4.class)
public class RuntimeSmokeTest {
    @Test public void embeddedTerminalAndOAuthLinksAreUsable() throws Exception {
        assertTrue(RuntimeService.allowedAuthUrl("https://auth.openai.com/oauth/authorize?client_id=example&state=test&redirect_uri=http%3A%2F%2Flocalhost%3A1455%2Fauth%2Fcallback","codex"));
        assertFalse(RuntimeService.allowedAuthUrl("https://auth.openai.com/error","codex"));
        assertFalse(RuntimeService.allowedAuthUrl("https://auth.openai.com/oauth/authorize?client_id=example","codex"));
        assertTrue(RuntimeService.allowedAuthUrl("https://accounts.google.com/o/oauth2/v2/auth?client_id=example&redirect_uri=http%3A%2F%2F127.0.0.1%3A8000","gemini"));
        assertFalse(RuntimeService.allowedAuthUrl("https://accounts.google.com.example.org/o/oauth2/v2/auth?client_id=example&redirect_uri=test","gemini"));
        assertTrue(RuntimeService.allowedAuthUrl("https://auth.openai.com/codex/device","codex-device"));
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)) {
            long until=SystemClock.elapsedRealtime()+30000;
            boolean ready=false;
            while(SystemClock.elapsedRealtime()<until) {
                CountDownLatch latch=new CountDownLatch(1);
                AtomicReference<String> value=new AtomicReference<>("");
                scenario.onActivity(a->{
                    WebView web=(WebView)((android.view.ViewGroup)a.findViewById(android.R.id.content)).getChildAt(0);
                    web.evaluateJavascript("(function(){try{if(typeof window.Terminal!=='function'||typeof authPoll!=='function')return false;var el=document.createElement('div');el.style.width='300px';el.style.height='200px';document.body.appendChild(el);var t=new window.Terminal({cols:30,rows:5});t.open(el);var ok=!!el.querySelector('.xterm');t.dispose();el.remove();var old=loadedBranches;var prior=document.getElementById('branch').value;var search=document.getElementById('branch-filter');var oldFilter=search.value;loadedBranches=normalizeBranchList(['main','dev','feature/android','release/1.2','main']);search.value='';document.getElementById('branch').value='main';renderBranches();var all=document.getElementById('branch-list').options.length===5;search.value='feature';renderBranches();var filtered=document.getElementById('branch-list').options.length===2;loadedBranches=old;search.value=oldFilter;document.getElementById('branch').value=prior;renderBranches();return ok&&all&&filtered&&!!document.querySelector('#planner-agent select[data-field=model]')&&!!document.querySelector('#reviewer-agent select[data-field=provider]')&&!!document.querySelector('#workers select[data-field=model]')&&!!document.getElementById('add-attachment')&&typeof NativeDesk.attachments==='function'&&typeof NativeDesk.submitGeminiCode==='function'&&typeof submitGeminiCode==='function'&&document.getElementById('gemini-code').type==='password'&&document.getElementById('gemini-code-box').classList.contains('hidden')}catch(e){return false}})()",result->{value.set(result);latch.countDown();});
                });
                if(latch.await(5,TimeUnit.SECONDS)&&"true".equals(value.get())){ready=true;break;}
                SystemClock.sleep(500);
            }
            assertTrue("WebView terminal or task controls failed to render",ready);
        }
    }
    private String evaluate(ActivityScenario<MainActivity> scenario,String script) throws Exception {
        CountDownLatch latch=new CountDownLatch(1);
        AtomicReference<String> value=new AtomicReference<>("");
        scenario.onActivity(a->{
            WebView web=(WebView)((android.view.ViewGroup)a.findViewById(android.R.id.content)).getChildAt(0);
            web.evaluateJavascript(script,result->{value.set(result);latch.countDown();});
        });
        assertTrue("JavaScript callback timed out",latch.await(8,TimeUnit.SECONDS));
        return value.get();
    }
    private void awaitJs(ActivityScenario<MainActivity> scenario,String script) throws Exception {
        long until=SystemClock.elapsedRealtime()+20000;
        while(SystemClock.elapsedRealtime()<until){
            if("true".equals(evaluate(scenario,script)))return;
            SystemClock.sleep(200);
        }
        fail("Expected WebView condition: "+script);
    }
    private void pressConfirmation(ActivityScenario<MainActivity> scenario,boolean accept) {
        long until=SystemClock.elapsedRealtime()+15000;
        while(SystemClock.elapsedRealtime()<until){
            final boolean[] clicked={false};
            scenario.onActivity(a->{
                android.app.AlertDialog dialog=a.currentConfirmation();
                if(dialog!=null&&dialog.isShowing()){
                    dialog.getButton(accept?android.content.DialogInterface.BUTTON_POSITIVE:android.content.DialogInterface.BUTTON_NEGATIVE).performClick();
                    clicked[0]=true;
                }
            });
            if(clicked[0])return;
            SystemClock.sleep(150);
        }
        fail("Native confirmation dialog did not appear");
    }
    @Test public void taskButtonConfirmsAndSubmitsExactlyOnce() throws Exception {
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)){
            awaitJs(scenario,"typeof taskSpec==='function'&&!!document.getElementById('launch-status')");
            // Exercise the real WebView and native confirmation UI, with only
            // the remote response stubbed. No user credentials or live model calls.
            assertEquals("true",evaluate(scenario,
                "(function(){window.fixturePosts=0;window.fixtureReject=false;"+
                "window.fixtureJob={id:'1234567890abcdef',status:'queued',repo:'example/fixture',branch:'main',objective:'Fixture',created:1,updated:1,tasks:[],attachments:[],test_result:'not_run',review:null,reviewer:{provider:'codex'},error:null};"+
                "api=async function(method,path,body){if(method==='POST'&&path==='/jobs'){window.fixturePosts++;if(window.fixtureReject)throw Error('Fixture motor recusou');return {job:window.fixtureJob}}if(path==='/health')return {ok:true};if(path==='/jobs')return {jobs:[window.fixtureJob]};if(path==='/jobs/'+window.fixtureJob.id)return {job:window.fixtureJob,log:'fixture'};return {}};"+
                "setOnline(true);workers=[{provider:'codex',model:'',effort:'',task:''}];plannerChoice={provider:'codex',model:'',effort:''};reviewerChoice={provider:'codex',model:'',effort:''};selectedAttachments.clear();$('repo').value='example/fixture';$('branch').value='main';$('objective').value='';$('mode').value='auto';$('relaxed').checked=false;$('start-job').click();return window.fixturePosts===0&&$('launch-status').textContent.includes('objetivo')})()"));
            evaluate(scenario,"$('objective').value='Fixture';$('relaxed').checked=true;true");
            scenario.onActivity(a->{
                WebView web=(WebView)((android.view.ViewGroup)a.findViewById(android.R.id.content)).getChildAt(0);
                web.evaluateJavascript("document.getElementById('start-job').click()",null);
            });
            pressConfirmation(scenario,false);
            awaitJs(scenario,"window.fixturePosts===0&&!creatingJob&&$('launch-status').textContent.includes('não autorizada')");
            scenario.onActivity(a->{
                WebView web=(WebView)((android.view.ViewGroup)a.findViewById(android.R.id.content)).getChildAt(0);
                web.evaluateJavascript("document.getElementById('start-job').click()",null);
            });
            pressConfirmation(scenario,true);
            awaitJs(scenario,"window.fixturePosts===1&&!creatingJob&&jobId==='1234567890abcdef'&&activeTab==='jobs'");
            assertEquals("true",evaluate(scenario,"(function(){tab('work');window.fixtureReject=true;$('relaxed').checked=false;$('start-job').click();return true})()"));
            awaitJs(scenario,"window.fixturePosts===2&&!creatingJob&&$('launch-status').textContent.includes('Fixture motor recusou')");
        }
    }
    @Test public void preparesCodexHomeWithoutOverwritingExistingData() throws Exception {
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)) {
            final java.io.File[] cache={null};
            scenario.onActivity(a->cache[0]=a.getCacheDir());
            java.nio.file.Path home=java.nio.file.Files.createTempDirectory(cache[0].toPath(),"codex-home-test");
            java.nio.file.Path codex=home.resolve(".codex");
            java.nio.file.Path fixture=codex.resolve("config.toml");
            try{
                assertFalse(java.nio.file.Files.exists(codex));
                RuntimeService.prepareAccountHome(home.toFile());
                assertTrue(java.nio.file.Files.isDirectory(codex));
                byte[] old="fixture = true\n".getBytes(java.nio.charset.StandardCharsets.UTF_8);
                java.nio.file.Files.write(fixture,old);
                RuntimeService.prepareAccountHome(home.toFile());
                assertArrayEquals(old,java.nio.file.Files.readAllBytes(fixture));
            }finally{
                java.nio.file.Files.deleteIfExists(fixture);
                java.nio.file.Files.deleteIfExists(codex);
                java.nio.file.Files.deleteIfExists(home);
            }
        }
    }
    @Test public void installedRuntimeStartsAndChecksAllClis() {
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(MainActivity::startRuntime);
            long until=SystemClock.elapsedRealtime()+480000;
            while(SystemClock.elapsedRealtime()<until) {
                if("online".equals(RuntimeService.phase)) {
                    try {
                        assertNotNull(RuntimeService.instance);
                        assertTrue("Actual Codex login status failed on fresh Android install",RuntimeService.instance.probeCodexLoginStatus());
                        boolean taskOk=RuntimeService.instance.probeTaskLaunch();
                        final String[] taskDiagnostic={""};
                        scenario.onActivity(a->taskDiagnostic[0]=RuntimeService.state(a).optString("log"));
                        assertTrue("Task launch integration failed: "+taskDiagnostic[0],taskOk);
                        assertFalse("Stale authorization session accepted",RuntimeService.instance.submitGeminiCode(-1,"fixture-code"));
                        assertTrue("Bundled Antigravity startup failed",RuntimeService.instance.probeAgy());
                        boolean ok=RuntimeService.instance.probeGeminiLogin();
                        final String[] diagnostic={""};
                        scenario.onActivity(a->diagnostic[0]=RuntimeService.state(a).optString("log"));
                        assertTrue("Gemini CLI manual-login PTY probe failed: "+diagnostic[0],ok);
                    }
                    catch(Exception e){fail("CLI authentication preflight error: "+e.getClass().getSimpleName());}
                    return;
                }
                if("failed".equals(RuntimeService.phase))break;
                SystemClock.sleep(1500);
            }
            final String[] state={""};
            scenario.onActivity(a->state[0]=RuntimeService.state(a).toString());
            fail("Runtime nao iniciou: "+state[0]);
        }
    }
}
