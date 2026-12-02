package com.agentdesk.mobile;

import android.app.*;
import android.content.*;
import android.net.*;
import android.os.*;
import java.lang.Process;
import android.system.Os;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.*;
import java.util.concurrent.*;
import java.util.regex.*;
import java.util.zip.*;

public final class RuntimeService extends Service {
    static final int PORT = 18765;
    static final String VERSION = "0.3.1";
    private static final int NOTIFICATION = 202;
    private static final Object LOCK = new Object();
    private static final ExecutorService IO = Executors.newCachedThreadPool();
    static volatile RuntimeService instance;
    static volatile String phase = "idle";
    static volatile String message = "Ambiente ainda nao iniciado.";
    private static volatile String diagnostic = "";
    private static final int LIMIT = 42000;
    private volatile Process motor, probe, auth;
    private volatile boolean closing;
    private File base, workspace, root;
    private String token;
    private PowerManager.WakeLock wake;
    private static final Object AUTH = new Object();
    private static ByteArrayOutputStream transcript = new ByteArrayOutputStream();
    private static long offset = 0, session = 0;
    private static volatile String provider = "", authMessage = "", authMode = "";
    private static volatile boolean authActive;
    private static boolean authStopping;
    private static boolean geminiCodeRequired;
    private String pendingLogin;
    private long authStarted;
    private boolean manualReady;
    private static volatile String authUrl = "";
    private static final Pattern URL = Pattern.compile("https://[^\\s\\u001b<>\"']{4,3500}");
    private static final Pattern SECRET = Pattern.compile("(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{25,})");

    static void requestStart(Context ctx) {
        Intent i = new Intent(ctx, RuntimeService.class);
        ctx.startForegroundService(i);
    }
    static JSONObject state(Context ctx) {
        JSONObject j = new JSONObject();
        try {
            String log = diagnostic;
            if (log.isEmpty()) log = ctx.getSharedPreferences("desk", MODE_PRIVATE).getString("runtime_diagnostic", "");
            j.put("phase",phase).put("result",message).put("log",log)
             .put("installed",new File(ctx.getFilesDir(),"linux-v2/ready").isFile());
        } catch(Exception ignored) {}
        return j;
    }
    private void record(String text) {
        synchronized(LOCK) {
            String clean = SECRET.matcher(text).replaceAll("[segredo ocultado]");
            diagnostic += new java.text.SimpleDateFormat("HH:mm:ss",Locale.ROOT).format(new Date())+" "+clean+"\n";
            if(diagnostic.length()>LIMIT) diagnostic=diagnostic.substring(diagnostic.length()-LIMIT);
            getSharedPreferences("desk",MODE_PRIVATE).edit().putString("runtime_diagnostic",diagnostic).apply();
        }
    }
    private void stage(String value, String detail) {
        phase=value; message=detail; record(detail);
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.notify(NOTIFICATION,notification(detail));
    }
    private Notification notification(String text) {
        Intent open=new Intent(this,MainActivity.class);
        PendingIntent p=PendingIntent.getActivity(this,1,open,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop=PendingIntent.getService(this,2,new Intent(this,RuntimeService.class).setAction("stop"),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this,"agentdesk_engine").setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentTitle("AgentDesk · Motor local").setContentText(text).setContentIntent(p)
            .setOngoing(true).addAction(new Notification.Action.Builder(null,"Parar",stop).build()).build();
    }
    @Override public void onCreate() {
        super.onCreate(); instance=this; closing=false;
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("agentdesk_engine","Motor local",NotificationManager.IMPORTANCE_LOW));
        startForeground(NOTIFICATION,notification("Preparando ambiente..."));
        base=getFilesDir(); workspace=new File(base,"workspace"); root=new File(base,"linux-v2");
        token=getSharedPreferences("desk",MODE_PRIVATE).getString("rpc",null);
    }
    @Override public int onStartCommand(Intent intent,int flags,int id) {
        if(intent!=null && "stop".equals(intent.getAction())) {stopSelf();return START_NOT_STICKY;}
        synchronized(LOCK) {
            if("preparing".equals(phase)||"starting".equals(phase)||"online".equals(phase)) return START_NOT_STICKY;
            diagnostic=""; phase="preparing"; message="Verificando ambiente Linux...";
        }
        IO.execute(this::launch);
        return START_NOT_STICKY;
    }
    @Override public IBinder onBind(Intent i){return null;}
    private static void mkdir(File f) throws IOException {
        if(!f.isDirectory() && !f.mkdirs()) throw new IOException("Falha ao criar "+f.getName());
    }
    private static void write(File f,String s) throws IOException {
        mkdir(f.getParentFile());
        try(FileOutputStream out=new FileOutputStream(f)){out.write(s.getBytes(StandardCharsets.UTF_8));}
    }
    private static void delete(File f) throws IOException {
        if(!Files.isSymbolicLink(f.toPath()) && f.isDirectory()) {
            File[] items=f.listFiles(); if(items!=null) for(File child:items) delete(child);
        }
        if(Files.exists(f.toPath(),java.nio.file.LinkOption.NOFOLLOW_LINKS) && !f.delete()) throw new IOException("Nao foi possivel remover "+f.getName());
    }
    private static File safe(File dir,String path) throws IOException {
        if(path.startsWith("/")||path.indexOf('\0')>=0)throw new IOException("Caminho invalido");
        File file=new File(dir,path);
        if(!file.getCanonicalPath().startsWith(dir.getCanonicalPath()+File.separator))throw new IOException("Arquivo fora do runtime");
        return file;
    }
    private void install() throws Exception {
        if(new File(root,"ready").isFile()) return;
        if(base.getUsableSpace()<1700L*1024*1024)throw new IOException("Espaco insuficiente. Libere pelo menos 1,7 GB.");
        File stageDir=new File(base,"linux-v2-staging");
        delete(stageDir); mkdir(stageDir);
        stage("preparing","Extraindo Linux, Git e agentes do APK...");
        String abi;
        Set<String> assets=new HashSet<>(Arrays.asList(getAssets().list("")));
        if(Arrays.asList(Build.SUPPORTED_ABIS).contains("arm64-v8a")&&assets.contains("runtime-arm64.zip"))abi="arm64";
        else if(Arrays.asList(Build.SUPPORTED_ABIS).contains("x86_64")&&assets.contains("runtime-x86_64.zip"))abi="x86_64";
        else throw new IOException("O APK nao contem um runtime compativel com "+Arrays.toString(Build.SUPPORTED_ABIS));
        String manifest=null;
        int count=0;
        try(ZipInputStream zip=new ZipInputStream(new BufferedInputStream(getAssets().open("runtime-"+abi+".zip"),65536))) {
            ZipEntry entry;
            byte[] buf=new byte[65536];
            while((entry=zip.getNextEntry())!=null) {
                if(closing) throw new IOException("Instalacao interrompida");
                String name=entry.getName();
                if(name.equals("manifest.json")) {
                    ByteArrayOutputStream tmp=new ByteArrayOutputStream();
                    int n;while((n=zip.read(buf))!=-1){if(tmp.size()+n>16000000)throw new IOException("Manifesto excede limite");tmp.write(buf,0,n);}
                    manifest=tmp.toString("UTF-8");
                } else {
                    if(!name.startsWith("rootfs/")&&!name.startsWith("host/"))throw new IOException("Entrada inesperada no runtime");
                    File file=safe(stageDir,name);
                    if(entry.isDirectory())mkdir(file);
                    else {mkdir(file.getParentFile());try(FileOutputStream out=new FileOutputStream(file)){int n;while((n=zip.read(buf))!=-1)out.write(buf,0,n);}}
                    count++;
                    if(count%1000==0)message="Preparando ambiente: "+count+" arquivos extraidos";
                }
                zip.closeEntry();
            }
        }
        if(manifest==null)throw new IOException("Runtime sem manifesto");
        JSONObject m=new JSONObject(manifest);
        JSONArray executables=m.getJSONArray("executables");
        for(int i=0;i<executables.length();i++)Os.chmod(safe(stageDir,executables.getString(i)).getPath(),0700);
        JSONArray links=m.getJSONArray("links");
        // Links are created only after writing regular files, never followed during extraction.
        List<File> paths=new ArrayList<>();
        for(int i=0;i<links.length();i++){
            JSONArray a=links.getJSONArray(i);File f=safe(stageDir,a.getString(0));mkdir(f.getParentFile());paths.add(f);
        }
        for(int i=0;i<links.length();i++){
            File f=paths.get(i); if(Files.exists(f.toPath(),java.nio.file.LinkOption.NOFOLLOW_LINKS))throw new IOException("Link sobrepoe arquivo");
            Os.symlink(links.getJSONArray(i).getString(1),f.getPath());
        }
        if(!new File(stageDir,"host/proot").isFile()||!new File(stageDir,"host/loader").isFile()||!new File(stageDir,"rootfs/usr/bin/python3").exists())throw new IOException("Runtime incompleto");
        write(new File(stageDir,"ready"),VERSION);
        delete(root);
        if(!stageDir.renameTo(root))throw new IOException("Falha ao ativar runtime");
        record("Runtime extraido: "+count+" arquivos. ABI "+abi);
    }
    private void setupWorkspace() throws Exception {
        mkdir(workspace);mkdir(new File(workspace,"auth-work"));mkdir(new File(workspace,"home"));mkdir(new File(workspace,"data"));mkdir(new File(workspace,"tmp"));mkdir(new File(workspace,"l2s"));
        mkdir(new File(root,"rootfs/opt/agentdesk"));mkdir(new File(root,"rootfs/root"));mkdir(new File(root,"rootfs/tmp"));
        for(String name:new String[]{"runner.py","auth_bridge.py","task_features.py","gemini_login.py"}){
            File destination=new File(workspace,name);
            try(InputStream in=getAssets().open(name);FileOutputStream out=new FileOutputStream(destination)){byte[] b=new byte[16384];int n;while((n=in.read(b))!=-1)out.write(b,0,n);}
        }
        write(new File(workspace,"token"),token+"\n");Os.chmod(new File(workspace,"token").getPath(),0600);
        write(new File(workspace,"browser"),"#!/bin/sh\numask 077\nfor arg do\n case \"$arg\" in https://*) printf '%s\\n' \"$arg\" > /opt/agentdesk/browser.url.tmp && mv /opt/agentdesk/browser.url.tmp /opt/agentdesk/browser.url; exit 0;; esac\ndone\nexit 1\n");
        Os.chmod(new File(workspace,"browser").getPath(),0700);
        StringBuilder dns=new StringBuilder();
        try {
            ConnectivityManager cm=getSystemService(ConnectivityManager.class);
            LinkProperties lp=cm.getLinkProperties(cm.getActiveNetwork());
            if(lp!=null)for(InetAddress ip:lp.getDnsServers())dns.append("nameserver ").append(ip.getHostAddress().split("%")[0]).append('\n');
        }catch(Exception ignored){}
        if(dns.length()==0)dns.append("nameserver 1.1.1.1\nnameserver 8.8.8.8\n");
        write(new File(root,"rootfs/etc/resolv.conf"),dns.toString());
        write(new File(root,"rootfs/etc/hosts"),"127.0.0.1 localhost\n::1 localhost\n");
        write(new File(root,"rootfs/etc/hostname"),"agentdesk\n");
    }
    private Process spawn(String... args) throws IOException {
        ArrayList<String> cmd=new ArrayList<>(Arrays.asList(new File(root,"host/proot").getPath(),
          "--kill-on-exit","--link2symlink","--sysvipc","-0","-r",new File(root,"rootfs").getPath(),"-w","/root",
          "-b","/dev","-b","/proc","-b","/sys","-b",workspace.getPath()+":/opt/agentdesk",
          "-b",new File(workspace,"home").getPath()+":/root",
          "/usr/bin/env","-i","HOME=/root","GEMINI_CLI_HOME=/root","USER=root","LOGNAME=root","LANG=C.UTF-8","TERM=xterm-256color",
          "PATH=/root/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin","BROWSER=/opt/agentdesk/browser","GH_BROWSER=/opt/agentdesk/browser",
          "TMPDIR=/tmp","SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt"));
        cmd.addAll(Arrays.asList(args));
        ProcessBuilder pb=new ProcessBuilder(cmd).directory(root).redirectErrorStream(true);
        Map<String,String> env=pb.environment();
        env.remove("LD_PRELOAD");
        env.put("LD_LIBRARY_PATH",new File(root,"host/lib").getPath());
        env.put("PROOT_LOADER",new File(root,"host/loader").getPath());
        if(new File(root,"host/loader32").isFile())env.put("PROOT_LOADER_32",new File(root,"host/loader32").getPath());
        env.put("PROOT_TMP_DIR",new File(workspace,"tmp").getPath());
        env.put("PROOT_NO_SECCOMP","1");
        env.put("PROOT_L2S_DIR",new File(workspace,"l2s").getPath());
        env.put("TMPDIR",new File(workspace,"tmp").getPath());
        return pb.start();
    }
    boolean probeGeminiLogin() throws Exception {
        Process p=spawn("/usr/bin/python3","-u","/opt/agentdesk/gemini_login.py","--probe");
        try{
            Future<?> output=IO.submit(()->drain(p,"[Gemini login probe]"));
            if(!p.waitFor(95,TimeUnit.SECONDS)){terminate(p);return false;}
            output.get(5,TimeUnit.SECONDS);
            return p.exitValue()==0;
        }finally{if(p.isAlive())terminate(p);}
    }
    private void drain(Process p,String tag) {
        try(BufferedReader in=new BufferedReader(new InputStreamReader(p.getInputStream(),StandardCharsets.UTF_8))){
            String line;while((line=in.readLine())!=null)record(tag+" "+line);
        }catch(IOException e){if(!closing)record(tag+" "+e);}
    }
    private boolean healthy() {
        HttpURLConnection c=null;
        try {
            c=(HttpURLConnection)new java.net.URL("http://127.0.0.1:"+PORT+"/health").openConnection();
            c.setConnectTimeout(1200);c.setReadTimeout(1200);c.setRequestProperty("Authorization","Bearer "+token);
            if(c.getResponseCode()!=200)return false;
            try(InputStream in=c.getInputStream()){ByteArrayOutputStream b=new ByteArrayOutputStream();byte[] buf=new byte[512];int n;while((n=in.read(buf))!=-1){if(b.size()+n>4096)return false;b.write(buf,0,n);}JSONObject j=new JSONObject(b.toString("UTF-8"));return j.optBoolean("ok")&&VERSION.equals(j.optString("version"));}
        }catch(Exception e){return false;}finally{if(c!=null)c.disconnect();}
    }
    private void launch(){
        try {
            if(token==null||!token.matches("[a-f0-9]{64}"))throw new IOException("Token local invalido");
            PowerManager pm=getSystemService(PowerManager.class);
            wake=pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"AgentDesk:Engine");wake.acquire();
            install();if(closing)return;setupWorkspace();
            stage("starting","Verificando Python, Git, Node, Codex, Gemini e GitHub CLI...");
            probe=spawn("/bin/sh","-c","set -e; python3 -c 'import subprocess; subprocess.check_call([\"/bin/true\"]); print(\"Python e subprocessos OK\")'; git --version; node --version; codex --version; gemini --version; gh --version; script --version");
            final Process check=probe;Future<?> output=IO.submit(()->drain(check,"[preflight]"));
            if(!check.waitFor(150,TimeUnit.SECONDS)){check.destroyForcibly();throw new IOException("Tempo limite na verificacao do runtime");}
            output.get(10,TimeUnit.SECONDS);
            if(check.exitValue()!=0)throw new IOException("Verificacao do ambiente falhou: codigo "+check.exitValue()+". Consulte o diagnostico.");
            if(closing)return;
            stage("starting","Iniciando coordenador local...");
            motor=spawn("/usr/bin/python3","-u","/opt/agentdesk/runner.py","--root","/opt/agentdesk/data","--token-file","/opt/agentdesk/token","--port",String.valueOf(PORT));
            final Process active=motor;IO.execute(()->drain(active,"[motor]"));
            long until=SystemClock.elapsedRealtime()+45000;
            while(!closing&&active.isAlive()&&SystemClock.elapsedRealtime()<until){if(healthy()){stage("online","Motor ativo. Conecte suas contas.");break;}Thread.sleep(400);}
            if(!"online".equals(phase))throw new IOException("Coordenador nao respondeu ao teste autenticado");
            int code=active.waitFor();if(!closing)throw new IOException("Motor encerrado: codigo "+code);
        }catch(Exception e){
            if(!closing){stage("failed","Falha: "+e.getMessage());if(motor!=null)motor.destroyForcibly();if(probe!=null)probe.destroyForcibly();releaseWake();}
        }
    }
    private void releaseWake(){PowerManager.WakeLock w=wake;if(w!=null&&w.isHeld())w.release();}
    static boolean allowedAuthUrl(String s,String mode) {
        try {
            if(s==null||s.length()>8192||s.matches("(?s).*\\s.*"))return false;
            Uri u=Uri.parse(s);String h=u.getHost(),p=u.getPath();
            if(!"https".equals(u.getScheme())||h==null||p==null||u.getUserInfo()!=null||(u.getPort()!=-1&&u.getPort()!=443))return false;
            switch(mode) {
                case "codex": return h.equals("auth.openai.com")&&p.endsWith("/authorize")&&u.getQueryParameter("client_id")!=null&&u.getQueryParameter("state")!=null&&u.getQueryParameter("redirect_uri")!=null;
                case "codex-device": return h.equals("auth.openai.com")&&p.equals("/codex/device");
                case "github": return h.equals("github.com")&&(p.equals("/login/device")||p.equals("/login/oauth/authorize"));
                case "agy": case "gemini": case "gemini-manual": return h.equals("accounts.google.com")&&p.contains("oauth")&&u.getQueryParameter("client_id")!=null&&u.getQueryParameter("redirect_uri")!=null;
                default:return false;
            }
        }catch(Exception e){return false;}
    }
    private static String withoutAnsi(String s) {
        return s.replaceAll("\\x1B\\][^\\x07]*(?:\\x07|\\x1B\\\\)","")
                .replaceAll("\\x1B\\[[0-?]*[ -/]*[@-~]","")
                .replaceAll("\\x1B[@-_]","");
    }
    static JSONObject authState(long cursor) {
        synchronized(AUTH) {
            try {
                RuntimeService s=instance;
                if(s!=null&&s.workspace!=null) {
                    File request=new File(s.workspace,"browser.url");
                    if(request.isFile()&&request.length()<8192){String u=new String(Files.readAllBytes(request.toPath()),StandardCharsets.UTF_8).trim();if(authActive&&!authStopping&&allowedAuthUrl(u,authMode))authUrl=u;}
                }
                byte[] bytes=transcript.toByteArray();
                int start=(int)Math.max(0,Math.min(bytes.length,cursor-offset));
                byte[] more=Arrays.copyOfRange(bytes,start,bytes.length);
                return new JSONObject().put("session",session).put("active",authActive).put("provider",provider).put("message",authMessage).put("mode",authMode).put("stopping",authStopping).put("needsCode",authActive&&!authStopping&&geminiCodeRequired).put("url",authActive&&!authStopping?authUrl:"")
                    .put("offset",offset+bytes.length).put("data",android.util.Base64.encodeToString(more,android.util.Base64.NO_WRAP));
            }catch(Exception e){return new JSONObject();}
        }
    }
    private boolean geminiCredentialsSaved() {
        try {
            File dir=new File(workspace,"home/.gemini");
            File creds=new File(dir,"oauth_creds.json"), settings=new File(dir,"settings.json");
            if(!creds.isFile()||!settings.isFile()||creds.length()>1048576||settings.length()>1048576)return false;
            JSONObject credential=new JSONObject(new String(Files.readAllBytes(creds.toPath()),StandardCharsets.UTF_8));
            JSONObject config=new JSONObject(new String(Files.readAllBytes(settings.toPath()),StandardCharsets.UTF_8));
            JSONObject security=config.optJSONObject("security");
            JSONObject authConfig=security==null?null:security.optJSONObject("auth");
            boolean stored=!credential.optString("refresh_token","").isEmpty()||!credential.optString("access_token","").isEmpty();
            return stored&&authConfig!=null&&"oauth-personal".equals(authConfig.optString("selectedType"));
        }catch(Exception ignored){return false;}
    }
    private static void terminate(Process p){
        if(p==null)return;
        try{
            p.destroy();
            if(!p.waitFor(3,TimeUnit.SECONDS)){p.destroyForcibly();p.waitFor(3,TimeUnit.SECONDS);}
        }catch(Exception ignored){p.destroyForcibly();}
    }
    private void requestAuthStopLocked(String reason){
        if(!authActive)return;
        authStopping=true;geminiCodeRequired=false;authUrl="";authMessage=reason;
        Process p=auth;
        if(p!=null)IO.execute(()->terminate(p));
    }
    void login(String name) {
        if(!"online".equals(phase)){authMessage="Inicie o motor primeiro.";return;}
        final String command;
        switch(name){
            case "agy-install":
                command="set -e; umask 077; cd /opt/agentdesk/auth-work; trap 'rm -f install-agy.sh' EXIT; curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --max-time 90 https://antigravity.google/cli/install.sh -o install-agy.sh; /bin/bash install-agy.sh --skip-path --skip-aliases; test -x /root/.local/bin/agy; /root/.local/bin/agy --version";
                break;
            case "agy":command="cd /opt/agentdesk/auth-work && /root/.local/bin/agy acp --login";break;
            case "codex":command="codex login";break;
            case "codex-device":command="codex login --device-auth";break;
            case "github":command="gh auth login --hostname github.com --git-protocol https --web && gh auth setup-git";break;
            case "gemini":command=null;break; // official CLI manual OAuth in private PTY
            case "gemini-manual":command="cd /opt/agentdesk/auth-work && NO_BROWSER=true gemini --skip-trust";break;
            default:return;
        }
        final long generation;
        synchronized(AUTH) {
            if(authActive){
                if(name.equals(authMode)&&!authStopping)return;
                pendingLogin=name;
                requestAuthStopLocked("Encerrando autorizacao anterior para conectar a outra conta...");
                return;
            }
            authActive=true;authStopping=false;geminiCodeRequired=false;manualReady=false;pendingLogin=null;authMode=name;
            provider=name.startsWith("codex")?"codex":name.startsWith("gemini")?"gemini":name.startsWith("agy")?"agy":name;
            authUrl="";authMessage="Preparando autorizacao oficial";transcript=new ByteArrayOutputStream();offset=0;
            generation=++session;authStarted=SystemClock.elapsedRealtime();
            new File(workspace,"browser.url").delete();new File(workspace,"browser.url.tmp").delete();
            record("[auth] Inicio: "+name);
        }
        IO.execute(()->runAuth(generation,name,command));
    }
    private void runAuth(long generation,String name,String command){
        Process child=null;
        String outcome="Autorizacao nao concluida.";
        boolean confirmed=false;
        try {
            child=command==null?spawn("/usr/bin/python3","-u","/opt/agentdesk/gemini_login.py"):
                spawn("/usr/bin/script","-qefc","stty cols 52 rows 20; "+command,"/dev/null");
            synchronized(AUTH){
                if(closing||generation!=session||authStopping){final Process old=child;IO.execute(()->terminate(old));return;}
                auth=child;authMessage="agy-install".equals(name)?"Baixando e verificando o agente oficial do Google...":"Aguardando autorizacao oficial. Abra o navegador quando o link estiver disponivel.";
            }
            final Process active=child;
            // The process and its authorization link have a bounded lifetime.
            // For manual Gemini login, close the chat once credentials and the
            // selected method are present; do not treat the chat prompt alone as success.
            IO.execute(()->{
                long until=SystemClock.elapsedRealtime()+360000;
                while(active.isAlive()&&!closing&&SystemClock.elapsedRealtime()<until){
                    try{Thread.sleep(600);}catch(InterruptedException e){return;}
                    synchronized(AUTH){
                        if(generation!=session||authStopping)return;
                        if("gemini-manual".equals(name)&&manualReady&&geminiCredentialsSaved()){
                            authMessage="Credencial Google salva. Finalizando sessao de login...";
                            try{active.getOutputStream().write("/quit\r".getBytes(StandardCharsets.UTF_8));active.getOutputStream().flush();}catch(IOException ignored){}
                            final Process p=active;
                            IO.execute(()->{try{if(!p.waitFor(5,TimeUnit.SECONDS))terminate(p);}catch(Exception ignored){terminate(p);}});
                            return;
                        }
                    }
                }
                synchronized(AUTH){if(generation==session&&authActive&&active.isAlive())requestAuthStopLocked("Tempo limite da autorizacao. Tente novamente.");}
            });
            if("gemini".equals(name)){
                try(BufferedReader in=new BufferedReader(new InputStreamReader(child.getInputStream(),StandardCharsets.UTF_8))){
                    String line;
                    while((line=in.readLine())!=null){
                        synchronized(AUTH){
                            if(generation!=session)break;
                            if(authStopping)continue;
                            if(allowedAuthUrl(line,name)){
                                authUrl=line;geminiCodeRequired=false;
                                authMessage="Abra a autorizacao Google no navegador.";
                            }else if(line.equals("AGENTDESK_CODE_REQUIRED")){
                                geminiCodeRequired=true;
                                authMessage="Cole o codigo de verificacao mostrado pelo Google no campo abaixo.";
                            }else if(line.equals("AGENTDESK_CODE_SENT")){
                                geminiCodeRequired=false;authUrl="";
                                authMessage="Validando o codigo com o Google...";
                            }else if(line.equals("AGENTDESK_AUTH_OK")){
                                confirmed=true;geminiCodeRequired=false;authUrl="";
                                authMessage="Credencial Google salva. Finalizando...";
                            }else if(line.length()<1000){
                                byte[] bytes=(line+"\r\n").getBytes(StandardCharsets.UTF_8);
                                if(transcript.size()+bytes.length<32000)transcript.write(bytes,0,bytes.length);
                            }
                        }
                    }
                }
            }else try(InputStream in=child.getInputStream()){
                byte[] buf=new byte[4096];int n;
                while((n=in.read(buf))!=-1){
                    synchronized(AUTH){
                        if(generation!=session)break;
                        if(authStopping)continue;
                        transcript.write(buf,0,n);
                        if(transcript.size()>256000){byte[] old=transcript.toByteArray();int cut=old.length-180000;offset+=cut;transcript.reset();transcript.write(old,cut,old.length-cut);}
                        byte[] all=transcript.toByteArray();
                        String tail=new String(all,Math.max(0,all.length-12000),Math.min(12000,all.length),StandardCharsets.UTF_8);
                        String plain=withoutAnsi(tail);
                        if(name.startsWith("gemini")&&(plain.contains("Type your message")||plain.contains("Authentication succeeded")))manualReady=true;
                        Matcher matcher=URL.matcher(plain);
                        while(matcher.find()){
                            String u=matcher.group().replaceAll("[).,]+$","");
                            if(matcher.end()<plain.length()&&allowedAuthUrl(u,name))authUrl=u;
                        }
                        if("gemini".equals(name)&&plain.contains("AGENTDESK_AUTH_OK")){
                            confirmed=true;authUrl="";authMessage="Autorizacao Google confirmada. Finalizando...";
                        }
                    }
                }
            }
            if(!child.waitFor(10,TimeUnit.SECONDS))terminate(child);
            int code=child.exitValue();
            if(name.startsWith("gemini")){
                boolean saved=geminiCredentialsSaved();
                if(saved&&("gemini".equals(name)?confirmed&&code==0:manualReady||code==0))outcome="Credencial Google salva. A conta sera atualizada automaticamente.";
                else outcome="Login Google nao confirmado (codigo "+code+"). Tente novamente ou use a alternativa manual.";
                record("[auth] "+name+" terminou: codigo "+code+", credencial="+saved+", confirmacao CLI="+confirmed);
            }else{
                outcome="agy-install".equals(name)?(code==0?"Antigravity instalada. Toque em Entrar para conectar a conta Google.":"Instalacao nao concluida (codigo "+code+"). Consulte a saida."):(code==0?"Autorizacao concluida. Atualizando conta...":"Autorizacao nao concluida (codigo "+code+"). Tente novamente.");
                record("[auth] "+name+" terminou: codigo "+code);
            }
        }catch(Exception e){
            outcome="Falha na autorizacao. Tente novamente.";
            record("[auth] Falha "+name+": "+e.getClass().getSimpleName());
        }finally{
            if(child!=null&&child.isAlive())terminate(child);
            String next=null;
            synchronized(AUTH){
                if(generation==session){
                    if(!authStopping)authMessage=outcome;
                    else if(pendingLogin==null)authMessage="Autorizacao encerrada.";
                    authActive=false;authStopping=false;geminiCodeRequired=false;auth=null;authUrl="";
                    new File(workspace,"browser.url").delete();new File(workspace,"browser.url.tmp").delete();
                    next=pendingLogin;pendingLogin=null;
                }
            }
            if(next!=null&&!closing)login(next);
        }
    }
    boolean submitGeminiCode(long generation,String code){
        if(code==null||!code.matches("[A-Za-z0-9._~+/%=-]{1,4096}"))return false;
        synchronized(AUTH){
            Process p=auth;
            if(generation!=session||!authActive||authStopping||!"gemini".equals(authMode)||!geminiCodeRequired||p==null||!p.isAlive())return false;
            geminiCodeRequired=false;
            authUrl="";
            authMessage="Enviando codigo a sessao oficial...";
            IO.execute(()->{
                try{synchronized(p){p.getOutputStream().write((code+"\n").getBytes(StandardCharsets.US_ASCII));p.getOutputStream().flush();}}
                catch(IOException e){synchronized(AUTH){if(generation==session&&authActive&&!authStopping){authMessage="Nao foi possivel enviar o codigo. Reinicie a autorizacao.";requestAuthStopLocked(authMessage);}}}
            });
            return true;
        }
    }
    void input(byte[] data) {
        Process p=auth;
        if(p==null||!authActive||authStopping||"gemini".equals(authMode)||data.length>8192)return;
        IO.execute(()->{try{synchronized(p){p.getOutputStream().write(data);p.getOutputStream().flush();}}catch(IOException ignored){}});
    }
    void stopAuth(){synchronized(AUTH){pendingLogin=null;requestAuthStopLocked("Encerrando autorizacao...");}}
    @Override public void onDestroy(){
        closing=true;synchronized(AUTH){pendingLogin=null;authStopping=true;session++;authUrl="";}if(auth!=null)auth.destroyForcibly();if(probe!=null)probe.destroyForcibly();if(motor!=null)motor.destroyForcibly();releaseWake();
        phase="idle";message="Motor parado.";synchronized(AUTH){authActive=false;authStopping=false;geminiCodeRequired=false;auth=null;}instance=null;super.onDestroy();
    }
}
