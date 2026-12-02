package com.agentdesk.mobile;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import android.os.SystemClock;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;
@RunWith(AndroidJUnit4.class)
public class RuntimeSmokeTest {
    @Test public void installedRuntimeStartsAndChecksAllClis() {
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(MainActivity::startRuntime);
            long until=SystemClock.elapsedRealtime()+480000;
            while(SystemClock.elapsedRealtime()<until) {
                if("online".equals(RuntimeService.phase)) return;
                if("failed".equals(RuntimeService.phase))break;
                SystemClock.sleep(1500);
            }
            final String[] state={""};
            scenario.onActivity(a->state[0]=RuntimeService.state(a).toString());
            fail("Runtime nao iniciou: "+state[0]);
        }
    }
}
