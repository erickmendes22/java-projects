package com.agentdesk.mobile;

import android.app.*;
import android.content.*;
import android.net.Uri;
import android.os.*;
import android.webkit.*;
import android.widget.Toast;
import org.json.JSONObject;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.*;

public class MainActivity extends Activity {
    private final ExecutorService network=Executors.newFixedThreadPool(4);
    private WebView view;
    private String token;
    private static final String LOCAL="http://127.0.0.1:"+RuntimeService.PORT;
    private static final String ROOT="file:///android_asset/index.html";
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        token=getSharedPreferences("desk",MODE_PRIVATE).getString("rpc",null);
        if(token==null||!token.matches("[a-f0-9]{64}")){
            byte[] random=new byte[32];new SecureRandom().nextBytes(random);
            StringBuilder s=new StringBuilder();for(byte b:random)s.append(String.format(Locale.ROOT,"%02x",b&255));
            token=s.toString();getSharedPreferences("desk",MODE_PRIVATE).edit().putString("rpc",token).commit();
        }
        view=new WebView(this);view.setBackgroundColor(0xff101723);
        view.getSettings().setJavaScriptEnabled(true);view.getSettings().setDomStorageEnabled(true);
        view.getSettings().setAllowFileAccess(false);view.getSettings().setAllowContentAccess(false);
        view.getSettings().setAllowFileAccessFromFileURLs(false);view.getSettings().setAllowUniversalAccessFromFileURLs(false);
        view.getSettings().setBlockNetworkLoads(true);view.getSettings().setJavaScriptCanOpenWindowsAutomatically(false);
        view.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest req){return true;}
        });
        view.addJavascriptInterface(new Bridge(),"NativeDesk");setContentView(view);view.loadUrl(ROOT);
    }
    void startRuntime(){RuntimeService.requestStart(this);}
    private void notifyText(String s){Toast.makeText(this,s,Toast.LENGTH_LONG).show();}
    private void openUrl(String url){
        try{Uri u=Uri.parse(url);if(!"https".equals(u.getScheme())||u.getHost()==null)throw new Exception();startActivity(new Intent(Intent.ACTION_VIEW,u));}
        catch(Exception e){notifyText("Nao foi possivel abrir o navegador.");}
    }
    private void resolve(String id,boolean ok,String body){
        runOnUiThread(()->{if(view!=null)view.evaluateJavascript("window.deskResolve("+JSONObject.quote(id)+","+ok+","+JSONObject.quote(body)+")",null);});
    }
    private static byte[] read(InputStream in,int limit)throws Exception{
        if(in==null)return new byte[0];
        ByteArrayOutputStream b=new ByteArrayOutputStream();byte[] buf=new byte[8192];int n;
        while((n=in.read(buf))!=-1){if(b.size()+n>limit)throw new IOException("Resposta excede limite");b.write(buf,0,n);}return b.toByteArray();
    }
    private final class Bridge {
        @JavascriptInterface public void api(String id,String method,String path,String body){
            if(!id.matches("[0-9]{1,12}")||!path.matches("/[A-Za-z0-9_./?%=&+:-]{0,1200}")||path.startsWith("//")||(!method.equals("GET")&&!method.equals("POST"))||body.length()>200000){resolve(id,false,"Requisicao invalida");return;}
            network.execute(()->{
                HttpURLConnection c=null;
                try{
                    c=(HttpURLConnection)new URL(LOCAL+path).openConnection();c.setInstanceFollowRedirects(false);
                    c.setConnectTimeout(1800);c.setReadTimeout(100000);c.setRequestMethod(method);c.setRequestProperty("Authorization","Bearer "+token);
                    if(method.equals("POST")){c.setDoOutput(true);c.setRequestProperty("Content-Type","application/json");byte[] bytes=body.getBytes(StandardCharsets.UTF_8);c.setFixedLengthStreamingMode(bytes.length);try(OutputStream out=c.getOutputStream()){out.write(bytes);}}
                    int status=c.getResponseCode();try(InputStream in=status>=200&&status<300?c.getInputStream():c.getErrorStream()){resolve(id,status>=200&&status<300,new String(read(in,4000000),StandardCharsets.UTF_8));}
                }catch(Exception e){resolve(id,false,"Motor indisponivel: "+RuntimeService.message);}
                finally{if(c!=null)c.disconnect();}
            });
        }
        @JavascriptInterface public String state(){return RuntimeService.state(MainActivity.this).toString();}
        @JavascriptInterface public String authState(String offset){try{return RuntimeService.authState(Long.parseLong(offset)).toString();}catch(Exception e){return "{}";}}
        @JavascriptInterface public void authInput(String data){
            try{RuntimeService s=RuntimeService.instance;if(s!=null&&data.length()<=12000)s.input(android.util.Base64.decode(data,android.util.Base64.DEFAULT));}catch(Exception ignored){}
        }
        @JavascriptInterface public void action(String name){
            runOnUiThread(()->{
                switch(name){
                    case "start":try{startRuntime();}catch(Exception e){notifyText(e.getMessage());}break;
                    case "stop":new AlertDialog.Builder(MainActivity.this).setTitle("Parar motor?").setMessage("As tarefas em andamento serão interrompidas. O trabalho local permanece salvo.").setPositiveButton("Parar",(d,w)->stopService(new Intent(MainActivity.this,RuntimeService.class))).setNegativeButton("Cancelar",null).show();break;
                    case "codex":case "codex-device":case "gemini":case "gemini-manual":case "github":if(RuntimeService.instance==null||!"online".equals(RuntimeService.phase)){notifyText("Inicie o motor primeiro.");break;}RuntimeService.instance.login(name);break;
                    case "auth-close":if(RuntimeService.instance!=null)RuntimeService.instance.stopAuth();break;
                    case "auth-browser":String u=RuntimeService.authState(0).optString("url","");if(!u.isEmpty())openUrl(u);else notifyText("Aguardando link de autorizacao.");break;
                    case "auth-copy-url":String link=RuntimeService.authState(0).optString("url","");if(!link.isEmpty()){ClipboardManager cb=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);cb.setPrimaryClip(ClipData.newPlainText("Autorizacao",link));notifyText("Link copiado. Abra somente no seu navegador.");}else notifyText("Aguardando link de autorizacao.");break;
                    case "codex-security":openUrl("https://chatgpt.com/#settings/Security");break;
                    case "diagnostics":Intent save=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("text/plain").putExtra(Intent.EXTRA_TITLE,"agentdesk-diagnostico.txt");startActivityForResult(save,8);break;
                    default:notifyText("Acao desconhecida.");
                }
            });
        }
        @JavascriptInterface public void copy(String s){if(s.length()<=400000)runOnUiThread(()->{ClipboardManager cb=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);cb.setPrimaryClip(ClipData.newPlainText("AgentDesk",s));notifyText("Copiado");});}
        @JavascriptInterface public void open(String u){runOnUiThread(()->openUrl(u));}
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==8&&result==RESULT_OK&&data!=null&&data.getData()!=null){
            try(OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")){
                out.write(("AgentDesk "+RuntimeService.VERSION+"\nAndroid "+Build.VERSION.RELEASE+" / "+Arrays.toString(Build.SUPPORTED_ABIS)+"\n"+RuntimeService.state(this).optString("log")).getBytes(StandardCharsets.UTF_8));notifyText("Diagnostico salvo.");
            }catch(Exception e){notifyText("Falha ao salvar diagnostico.");}
        }
    }
    @Override protected void onDestroy(){network.shutdownNow();if(view!=null){view.removeJavascriptInterface("NativeDesk");view.destroy();view=null;}super.onDestroy();}
}
