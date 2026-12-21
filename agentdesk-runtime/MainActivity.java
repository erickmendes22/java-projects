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
    private static final ExecutorService FILES=Executors.newSingleThreadExecutor();
    private static final int PICK_ATTACHMENTS=19, PICK_MODEL=20;
    private static volatile String modelImportStatus="";
    private static volatile boolean modelImporting;
    private static volatile boolean importing;
    private static volatile String importStatus="";
    private AttachmentStore attachments;
    private WebView view;
    private AlertDialog jsConfirmation;
    private String token;
    private static final String LOCAL="http://127.0.0.1:"+RuntimeService.PORT;
    private static final String ROOT="file:///android_asset/index.html";
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        attachments=new AttachmentStore(this);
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
        // Without a WebChromeClient, confirm() always returns false in WebView.
        // Only the bundled page can request confirmations; never auto-approve.
        view.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onJsConfirm(WebView v,String url,String message,JsResult result){
                if(v!=view||!ROOT.equals(url)||isFinishing()||isDestroyed()||jsConfirmation!=null){
                    result.cancel();return true;
                }
                final java.util.concurrent.atomic.AtomicBoolean answered=new java.util.concurrent.atomic.AtomicBoolean();
                final boolean[] approved={false};
                AlertDialog dialog=new AlertDialog.Builder(MainActivity.this)
                    .setTitle("Confirmar ação")
                    .setMessage(message)
                    .setPositiveButton("Confirmar",(d,w)->approved[0]=true)
                    .setNegativeButton("Cancelar",(d,w)->approved[0]=false)
                    .create();
                jsConfirmation=dialog;
                dialog.setOnDismissListener(d->{
                    if(jsConfirmation==dialog)jsConfirmation=null;
                    // Release the first dialog before resuming JS: a task can
                    // legitimately require both attachment and sandbox consent.
                    if(answered.compareAndSet(false,true)){
                        if(approved[0])result.confirm();else result.cancel();
                    }
                });
                try{dialog.show();}
                catch(RuntimeException ex){jsConfirmation=null;if(answered.compareAndSet(false,true))result.cancel();}
                return true;
            }
        });
        view.addJavascriptInterface(new Bridge(),"NativeDesk");setContentView(view);view.loadUrl(ROOT);
    }
    AlertDialog currentConfirmation(){return jsConfirmation;}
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
                }catch(java.net.SocketTimeoutException e){resolve(id,false,"Tempo limite aguardando o motor. Consulte Atividade antes de repetir a tarefa.");}
                catch(Exception e){resolve(id,false,"Falha de comunicacao ("+e.getClass().getSimpleName()+"): "+RuntimeService.message);}
                finally{if(c!=null)c.disconnect();}
            });
        }
        @JavascriptInterface public String modelStatus(){return modelImportStatus;}
        @JavascriptInterface public String attachments(){
            try{return new JSONObject().put("files",attachments.list()).put("busy",importing).put("message",importStatus).toString();}catch(Exception e){return "{}";}
        }
        @JavascriptInterface public void removeAttachment(String id){
            FILES.execute(()->{try{attachments.remove(id);importStatus="Anexo removido da biblioteca local.";}catch(Exception e){importStatus=e.getMessage();}});
        }
        @JavascriptInterface public String state(){return RuntimeService.state(MainActivity.this).toString();}
        @JavascriptInterface public String authState(String offset){try{return RuntimeService.authState(Long.parseLong(offset)).toString();}catch(Exception e){return "{}";}}
        @JavascriptInterface public boolean submitGeminiCode(String generation,String value){
            try{
                RuntimeService service=RuntimeService.instance;
                return service!=null&&generation.length()<=20&&value.length()<=4096&&service.submitGeminiCode(Long.parseLong(generation),value.trim());
            }catch(Exception ignored){return false;}
        }
        @JavascriptInterface public void authInput(String data){
            try{RuntimeService s=RuntimeService.instance;if(s!=null&&data.length()<=12000)s.input(android.util.Base64.decode(data,android.util.Base64.DEFAULT));}catch(Exception ignored){}
        }
        @JavascriptInterface public void action(String name){
            runOnUiThread(()->{
                switch(name){
                    case "import-model":
                        if(modelImporting){notifyText("Importação em andamento.");break;}
                        Intent model=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        startActivityForResult(model,PICK_MODEL);break;
                    case "attach-files":
                        if(importing){notifyText("Importacao em andamento.");break;}
                        Intent pick=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        try{startActivityForResult(pick,PICK_ATTACHMENTS);}catch(Exception e){notifyText("Nao foi possivel abrir o seletor de arquivos.");}break;
                    case "start":try{startRuntime();}catch(Exception e){notifyText(e.getMessage());}break;
                    case "stop":new AlertDialog.Builder(MainActivity.this).setTitle("Parar motor?").setMessage("As tarefas em andamento serão interrompidas. O trabalho local permanece salvo.").setPositiveButton("Parar",(d,w)->stopService(new Intent(MainActivity.this,RuntimeService.class))).setNegativeButton("Cancelar",null).show();break;
                    case "agy-install":
                        if(RuntimeService.instance==null||!"online".equals(RuntimeService.phase)){notifyText("Inicie o motor primeiro.");break;}
                        new AlertDialog.Builder(MainActivity.this).setTitle("Reparar Antigravity CLI?").setMessage("Extrair o binario oficial ja incluido no APK e verificar sua integridade. Nao exige download nem altera suas credenciais.").setPositiveButton("Instalar",(d,w)->{if(RuntimeService.instance!=null)RuntimeService.instance.login("agy-install");}).setNegativeButton("Cancelar",null).show();break;
                    case "agy":case "codex":case "codex-device":case "gemini":case "gemini-manual":case "github":if(RuntimeService.instance==null||!"online".equals(RuntimeService.phase)){notifyText("Inicie o motor primeiro.");break;}RuntimeService.instance.login(name);break;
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
        if(request==PICK_MODEL&&result==RESULT_OK&&data!=null&&data.getData()!=null&&!modelImporting){
            Uri uri=data.getData();modelImporting=true;modelImportStatus="Importando modelo GGUF...";
            FILES.execute(()->{
                File dir=new File(getFilesDir(),"workspace/data/models");dir.mkdirs();
                String id=UUID.randomUUID().toString().replace("-","");
                File temp=new File(dir,id+".tmp"),dest=new File(dir,id+".gguf"),meta=new File(dir,id+".json");
                try{
                    String name="Modelo "+id.substring(0,8)+".gguf";
                    try(android.database.Cursor cursor=getContentResolver().query(uri,new String[]{android.provider.OpenableColumns.DISPLAY_NAME},null,null,null)){if(cursor!=null&&cursor.moveToFirst())name=cursor.getString(0);}
                    try(InputStream in=getContentResolver().openInputStream(uri);FileOutputStream out=new FileOutputStream(temp)){
                        if(in==null)throw new IOException("Arquivo indisponível");
                        byte[] header=new byte[4];new DataInputStream(in).readFully(header);
                        if(!Arrays.equals(header,new byte[]{71,71,85,70}))throw new IOException("Formato inválido: selecione GGUF");
                        out.write(header);byte[] buf=new byte[1024*1024];long count=4;int n;
                        while((n=in.read(buf))!=-1){count+=n;if(count>20L*1024*1024*1024||dir.getUsableSpace()<256L*1024*1024)throw new IOException("Espaço insuficiente ou modelo acima de 20 GiB");out.write(buf,0,n);modelImportStatus="Importando: "+(count/1048576)+" MiB";}
                        out.getFD().sync();
                    }
                    if(!temp.renameTo(dest))throw new IOException("Falha ao concluir importação");
                    try(FileOutputStream out=new FileOutputStream(meta)){out.write(new JSONObject().put("name",name).toString().getBytes(StandardCharsets.UTF_8));}
                    modelImportStatus="Modelo importado: "+name;
                }catch(Exception e){temp.delete();dest.delete();meta.delete();modelImportStatus="Falha: "+e.getMessage();}
                finally{modelImporting=false;}
            });
            return;
        }
        if(request==PICK_ATTACHMENTS&&result==RESULT_OK&&data!=null){
            if(importing)return;
            final List<Uri> chosen=AttachmentStore.uris(data);
            if(chosen.isEmpty())return;
            importing=true;importStatus="Copiando arquivos para o armazenamento privado...";
            FILES.execute(()->{
                int ok=0;List<String> errors=new ArrayList<>();
                try{
                    for(Uri uri:chosen){
                        importStatus="Importando arquivo "+(ok+errors.size()+1)+" de "+chosen.size()+"...";
                        try{attachments.add(uri);ok++;}
                        catch(Exception e){errors.add(e.getMessage()==null?"Falha ao importar":e.getMessage());}
                    }
                }finally{
                    importStatus=ok+" arquivo(s) importado(s)."+(errors.isEmpty()?"":" "+String.join(" · ",errors));
                    importing=false;
                }
            });
            return;
        }
        if(request==8&&result==RESULT_OK&&data!=null&&data.getData()!=null){
            try(OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")){
                out.write(("AgentDesk "+RuntimeService.VERSION+"\nAndroid "+Build.VERSION.RELEASE+" / "+Arrays.toString(Build.SUPPORTED_ABIS)+"\n"+RuntimeService.state(this).optString("log")).getBytes(StandardCharsets.UTF_8));notifyText("Diagnostico salvo.");
            }catch(Exception e){notifyText("Falha ao salvar diagnostico.");}
        }
    }
    @Override protected void onDestroy(){if(jsConfirmation!=null){jsConfirmation.dismiss();jsConfirmation=null;}network.shutdownNow();if(view!=null){view.removeJavascriptInterface("NativeDesk");view.destroy();view=null;}super.onDestroy();}
}
