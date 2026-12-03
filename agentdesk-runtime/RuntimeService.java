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
    static final String VERSION = "0.3.4";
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
    private ConnectivityManager.NetworkCallback networkCallback;
    private final Object networkLock=new Object();
    private final Object agyLock=new Object();
    private static final Object AUTH = new Object();
    private static ByteArrayOutputStream transcript = new ByteArrayOutputStream();
    private static long offset = 0, session = 0;
    private static volatile String provider = "", authMessage = "", authMode = "";
    private static volatile boolean authActive;
    private static boolean authStopping;
    private static boolean geminiCodeRequired;
    private static boolean authCompleted;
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
    static void prepareAccountHome(File home) throws Exception {
        // CODEX_HOME is explicitly set by spawn(). Codex refuses to load its
        // configuration if the directory does not exist. Create it on the
        // Android side, before PRoot binds home to /root. Never remove or
        // replace an existing configuration or credential.
        mkdir(home);
        Os.chmod(home.getPath(),0700);
        File codex=new File(home,".codex");
        mkdir(codex);
        Os.chmod(codex.getPath(),0700);
    }
    private void setupWorkspace() throws Exception {
        mkdir(workspace);mkdir(new File(workspace,"auth-work"));
        prepareAccountHome(new File(workspace,"home"));
        mkdir(new File(workspace,"data"));mkdir(new File(workspace,"tmp"));mkdir(new File(workspace,"l2s"));
        mkdir(new File(root,"rootfs/opt/agentdesk"));mkdir(new File(root,"rootfs/root"));mkdir(new File(root,"rootfs/tmp"));
        for(String name:new String[]{"runner.py","auth_bridge.py","task_features.py","gemini_login.py","account_status.py"}){
            File destination=new File(workspace,name);
            try(InputStream in=getAssets().open(name);FileOutputStream out=new FileOutputStream(destination)){byte[] b=new byte[16384];int n;while((n=in.read(b))!=-1)out.write(b,0,n);}
        }
        write(new File(workspace,"token"),token+"\n");Os.chmod(new File(workspace,"token").getPath(),0600);
        write(new File(workspace,"browser"),"#!/bin/sh\numask 077\nfor arg do\n case \"$arg\" in https://*) printf '%s\\n' \"$arg\" > /opt/agentdesk/browser.url.tmp && mv /opt/agentdesk/browser.url.tmp /opt/agentdesk/browser.url; exit 0;; esac\ndone\nexit 1\n");
        Os.chmod(new File(workspace,"browser").getPath(),0700);
        write(new File(root,"rootfs/etc/hostname"),"agentdesk\n");
        refreshGuestDns();
    }
    private String runtimeAbi() throws IOException {
        Set<String> assets=new HashSet<>(Arrays.asList(getAssets().list("")));
        if(Arrays.asList(Build.SUPPORTED_ABIS).contains("arm64-v8a")&&assets.contains("runtime-arm64.zip"))return "arm64";
        if(Arrays.asList(Build.SUPPORTED_ABIS).contains("x86_64")&&assets.contains("runtime-x86_64.zip"))return "x86_64";
        throw new IOException("ABI do pacote nao suportada.");
    }
    private static String sha256(File file)throws Exception{
        java.security.MessageDigest hash=java.security.MessageDigest.getInstance("SHA-256");
        try(InputStream in=new BufferedInputStream(new FileInputStream(file))){
            byte[] buf=new byte[65536];int n;
            while((n=in.read(buf))!=-1)hash.update(buf,0,n);
        }
        StringBuilder text=new StringBuilder();
        for(byte v:hash.digest())text.append(String.format(Locale.ROOT,"%02x",v&255));
        return text.toString();
    }
    private void installBundledAgy()throws Exception{
        synchronized(agyLock){
            String abi=runtimeAbi();
            String expected;
            try(BufferedReader in=new BufferedReader(new InputStreamReader(getAssets().open("agy-"+abi+".sha256"),StandardCharsets.US_ASCII))){
                String line=in.readLine();expected=line==null?"":line.split("\\s+")[0];
            }
            if(!expected.matches("[a-f0-9]{64}"))throw new IOException("Manifesto Antigravity invalido.");
            File bin=new File(root,"rootfs/usr/local/bin");
            mkdir(bin);
            File destination=new File(bin,"agy");
            File marker=new File(root,"agy-"+abi+".installed");
            // Do not touch user home, credentials, Git configuration or the existing runtime.
            if(destination.isFile()&&!Files.isSymbolicLink(destination.toPath())&&marker.isFile()&&
                expected.equals(new String(Files.readAllBytes(marker.toPath()),StandardCharsets.US_ASCII).trim())&&expected.equals(sha256(destination)))return;
            if(base.getUsableSpace()<256L*1024*1024)throw new IOException("Libere espaco para extrair a Antigravity.");
            File staged=File.createTempFile(".agy-stage-",".bin",bin);
            try {
                try(InputStream in=getAssets().open("agy-"+abi+".bin");OutputStream out=new BufferedOutputStream(new FileOutputStream(staged))){
                    byte[] buf=new byte[65536];int n;long count=0;
                    while((n=in.read(buf))!=-1){
                        if(closing)throw new IOException("Instalacao interrompida.");
                        count+=n;if(count>512L*1024*1024)throw new IOException("Binario Antigravity excede limite.");
                        out.write(buf,0,n);
                    }
                }
                if(!expected.equals(sha256(staged)))throw new IOException("Checksum Antigravity nao confere.");
                Os.chmod(staged.getPath(),0700);
                Process check=spawn("/usr/local/bin/"+staged.getName(),"--version");
                try{
                    Future<?> output=IO.submit(()->drain(check,"[Antigravity]"));
                    if(!check.waitFor(40,TimeUnit.SECONDS)){terminate(check);throw new IOException("Tempo limite ao iniciar Antigravity.");}
                    output.get(5,TimeUnit.SECONDS);
                    if(check.exitValue()!=0)throw new IOException("Binario Antigravity nao executou: codigo "+check.exitValue());
                }finally{if(check.isAlive())terminate(check);}
                Files.move(staged.toPath(),destination.toPath(),java.nio.file.StandardCopyOption.ATOMIC_MOVE,java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                write(marker,expected+"\n");
                record("[Antigravity] Binario oficial instalado do APK, SHA-256 validado.");
            }finally{staged.delete();}
        }
    }
    private void refreshGuestDns(){
        synchronized(networkLock){
            if(closing)return;
            try {
                ConnectivityManager cm=getSystemService(ConnectivityManager.class);
                Network net=cm.getActiveNetwork();
                LinkProperties lp=net==null?null:cm.getLinkProperties(net);
                if(lp==null){record("[rede] Sem rede Android ativa; DNS Linux nao alterado.");return;}
                LinkedHashSet<String> servers=new LinkedHashSet<>();
                for(InetAddress ip:lp.getDnsServers()){
                    if(ip.isLinkLocalAddress()||ip.isLoopbackAddress()||ip.isAnyLocalAddress())continue;
                    servers.add(ip.getHostAddress().split("%")[0]);
                }
                if(!servers.isEmpty()){
                    StringBuilder dns=new StringBuilder("options timeout:2 attempts:2\n");
                    int i=0;for(String address:servers){if(i++>=3)break;dns.append("nameserver ").append(address).append('\n');}
                    File target=new File(root,"rootfs/etc/resolv.conf"),tmp=new File(root,"rootfs/etc/resolv.agentdesk.tmp");
                    write(tmp,dns.toString());
                    Files.move(tmp.toPath(),target.toPath(),java.nio.file.StandardCopyOption.ATOMIC_MOVE,java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                    record("[rede] DNS atualizado da rede Android ("+Math.min(servers.size(),3)+" servidores).");
                }else record("[rede] Android nao informou servidores DNS utilizaveis.");
                // Use the Android system resolver for provider hostnames; do not
                // hardcode IP addresses, public DNS servers or disable TLS.
                StringBuilder hosts=new StringBuilder("127.0.0.1 localhost\n::1 localhost\n");
                String[] names={"antigravity.google","accounts.google.com","oauth2.googleapis.com","codeassist.google.com","businessaicode.googleapis.com","aiplatform.googleapis.com","cloudcode-pa.googleapis.com","www.googleapis.com","github.com","api.github.com","auth.openai.com","chatgpt.com"};
                Map<String,Future<InetAddress[]>> queries=new LinkedHashMap<>();
                for(String name:names)queries.put(name,IO.submit(()->net.getAllByName(name)));
                long deadline=SystemClock.elapsedRealtime()+3500;
                int resolved=0;
                for(Map.Entry<String,Future<InetAddress[]>> item:queries.entrySet()){
                    try{
                        InetAddress[] addresses=item.getValue().get(Math.max(1,deadline-SystemClock.elapsedRealtime()),TimeUnit.MILLISECONDS);
                        int count=0;
                        for(InetAddress ip:addresses){
                            if(ip.isLoopbackAddress()||ip.isAnyLocalAddress()||ip.isLinkLocalAddress())continue;
                            if(count++>=4)break;
                            hosts.append(ip.getHostAddress().split("%")[0]).append(' ').append(item.getKey()).append('\n');
                        }
                        if(count>0)resolved++;
                    }catch(Exception ignored){item.getValue().cancel(true);}
                }
                if(closing||!net.equals(cm.getActiveNetwork()))return;
                File target=new File(root,"rootfs/etc/hosts"),tmp=new File(root,"rootfs/etc/hosts.agentdesk.tmp");
                write(tmp,hosts.toString());
                Files.move(tmp.toPath(),target.toPath(),java.nio.file.StandardCopyOption.ATOMIC_MOVE,java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                record("[rede] Resolucao nativa dos provedores: "+resolved+"/"+names.length+" enderecos; sem IP fixo.");
            }catch(Exception e){record("[rede] Falha ao atualizar DNS: "+e.getClass().getSimpleName());}
        }
    }
    private void watchNetwork(){
        if(networkCallback!=null)return;
        try {
            ConnectivityManager cm=getSystemService(ConnectivityManager.class);
            networkCallback=new ConnectivityManager.NetworkCallback(){
                @Override public void onLinkPropertiesChanged(Network n,LinkProperties properties){IO.execute(()->refreshGuestDns());}
                @Override public void onLost(Network n){IO.execute(()->refreshGuestDns());}
            };
            cm.registerDefaultNetworkCallback(networkCallback);
        }catch(Exception e){networkCallback=null;record("[rede] Monitor de rede indisponivel.");}
    }
    boolean probeAgy() throws Exception{
        Process check=spawn("/bin/sh","-c","set -e; command -v agy; agy --version; agy acp --help > /tmp/agy-help.txt 2>&1; if ! grep -q -- --login /tmp/agy-help.txt; then cat /tmp/agy-help.txt; exit 1; fi; rm -f /tmp/agy-help.txt");
        try{
            Future<?> output=IO.submit(()->drain(check,"[Antigravity probe]"));
            if(!check.waitFor(60,TimeUnit.SECONDS)){terminate(check);return false;}
            output.get(5,TimeUnit.SECONDS);
            return check.exitValue()==0;
        }finally{if(check.isAlive())terminate(check);}
    }
    private Process spawn(String... args) throws IOException {
        ArrayList<String> cmd=new ArrayList<>(Arrays.asList(new File(root,"host/proot").getPath(),
          "--kill-on-exit","--link2symlink","--sysvipc","-0","-r",new File(root,"rootfs").getPath(),"-w","/root",
          "-b","/dev","-b","/proc","-b","/sys","-b",workspace.getPath()+":/opt/agentdesk",
          "-b",new File(workspace,"home").getPath()+":/root",
          "/usr/bin/env","-i","HOME=/root","CODEX_HOME=/root/.codex","GEMINI_CLI_HOME=/root","GEMINI_FORCE_FILE_STORAGE=true","TZ=UTC","USER=root","LOGNAME=root","LANG=C.UTF-8","TERM=xterm-256color",
          "PATH=/usr/local/bin:/root/.local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin","BROWSER=/opt/agentdesk/browser","GH_BROWSER=/opt/agentdesk/browser",
          "TMPDIR=/tmp","SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt"));
        cmd.addAll(Arrays.asList("/bin/sh","-c","umask 077; exec \"$@\"", "agentdesk"));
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
    boolean probeCodexLoginStatus() throws Exception {
        // A fresh install is expected to return 1 with "Not logged in".
        // Merely running --version does NOT load the auth configuration.
        // Keep provider output private: only the classified outcome enters
        // the diagnostic log.
        Process p=spawn("/bin/sh","-c",
            "if [ \"$CODEX_HOME\" != \"$HOME/.codex\" ] || [ ! -d \"$CODEX_HOME\" ] || [ ! -w \"$CODEX_HOME\" ]; then echo 'CODEX_HOME indisponivel'; exit 2; fi; "+
            "result=$(codex login status 2>&1); rc=$?; "+
            "if printf '%s' \"$result\" | grep -qiE 'Error loading configuration|CODEX_HOME points to|could not create PATH aliases'; then echo 'Configuracao Codex invalida'; exit 3; fi; "+
            "if [ \"$rc\" -eq 0 ]; then echo 'Codex login status: sessao disponivel'; exit 0; fi; "+
            "if [ \"$rc\" -eq 1 ] && printf '%s\\n' \"$result\" | grep -qiE '^Not logged in[[:space:]]*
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
            watchNetwork();
            stage("starting","Verificando Antigravity integrada ao APK...");
            try{installBundledAgy();}catch(Exception e){record("[Antigravity] Instalacao local falhou: "+e.getMessage());}
            if(closing)return;
            stage("starting","Verificando Python, Git, Node, Codex, Gemini e GitHub CLI...");
            probe=spawn("/bin/sh","-c","set -e; python3 -c 'import subprocess; subprocess.check_call([\"/bin/true\"]); print(\"Python e subprocessos OK\")'; git --version; node --version; codex --version; gemini --version; gh --version; script --version");
            final Process check=probe;Future<?> output=IO.submit(()->drain(check,"[preflight]"));
            if(!check.waitFor(150,TimeUnit.SECONDS)){check.destroyForcibly();throw new IOException("Tempo limite na verificacao do runtime");}
            output.get(10,TimeUnit.SECONDS);
            if(check.exitValue()!=0)throw new IOException("Verificacao do ambiente falhou: codigo "+check.exitValue()+". Consulte o diagnostico.");
            if(closing)return;
            try{
                if(!probeCodexLoginStatus())record("[Codex] Verificacao da configuracao de login falhou. Outros agentes continuam disponiveis.");
            }catch(Exception e){record("[Codex] Falha na verificacao local: "+e.getClass().getSimpleName());}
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
                return new JSONObject().put("session",session).put("active",authActive).put("provider",provider).put("message",authMessage).put("mode",authMode).put("completed",authCompleted).put("stopping",authStopping).put("needsCode",authActive&&!authStopping&&geminiCodeRequired).put("url",authActive&&!authStopping?authUrl:"")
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
            case "agy-install":command=null;break; // local repair from signed APK
            case "agy":command="cd /opt/agentdesk/auth-work && /usr/local/bin/agy acp --login";break;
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
            authActive=true;authStopping=false;authCompleted=false;geminiCodeRequired=false;manualReady=false;pendingLogin=null;authMode=name;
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
            if("agy-install".equals(name)){
                synchronized(AUTH){if(generation!=session||authStopping)return;authMessage="Verificando e extraindo Antigravity do APK...";}
                installBundledAgy();
                if(!probeAgy())throw new IOException("Falha ao executar Antigravity instalada.");
                outcome="Antigravity instalada. Toque em Entrar para conectar sua conta Google.";
                return;
            }
            if(name.startsWith("codex")){
                // Repair a missing directory even if the engine was already
                // running; this does not overwrite existing credentials.
                prepareAccountHome(new File(workspace,"home"));
            }
            refreshGuestDns();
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
            synchronized(AUTH){if(generation==session&&!authStopping&&code==0)authCompleted=true;}
            if(name.startsWith("gemini")){
                boolean saved=geminiCredentialsSaved();
                if(saved&&("gemini".equals(name)?confirmed&&code==0:manualReady||code==0))outcome="Credencial Google salva. A conta sera atualizada automaticamente.";
                else outcome="Login Google nao confirmado (codigo "+code+"). Tente novamente ou use a alternativa manual.";
                record("[auth] "+name+" terminou: codigo "+code+", credencial="+saved+", confirmacao CLI="+confirmed);
            }else if("agy".equals(name)){
                outcome=code==0?"Autorizacao encerrada. Verificando se a sessao foi realmente salva...":"Autorizacao Google nao concluida (codigo "+code+").";
                record("[auth] agy encerrou: codigo "+code+"; verificacao independente necessaria.");
            }else{
                outcome="agy-install".equals(name)?(code==0?"Antigravity instalada. Toque em Entrar para conectar a conta Google.":"Instalacao nao concluida (codigo "+code+"). Consulte a saida."):(code==0?"Autorizacao concluida. Atualizando conta...":"Autorizacao nao concluida (codigo "+code+"). Tente novamente.");
                record("[auth] "+name+" terminou: codigo "+code);
            }
        }catch(Exception e){
            outcome="agy-install".equals(name)?"Instalacao local falhou. Consulte o diagnostico do motor.":"Falha na autorizacao. Tente novamente.";
            record("[auth] Falha "+name+": "+e.getClass().getSimpleName()+("agy-install".equals(name)?" — "+e.getMessage():""));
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
        closing=true;if(networkCallback!=null){try{getSystemService(ConnectivityManager.class).unregisterNetworkCallback(networkCallback);}catch(Exception ignored){}networkCallback=null;}synchronized(AUTH){pendingLogin=null;authStopping=true;session++;authUrl="";}if(auth!=null)auth.destroyForcibly();if(probe!=null)probe.destroyForcibly();if(motor!=null)motor.destroyForcibly();releaseWake();
        phase="idle";message="Motor parado.";synchronized(AUTH){authActive=false;authStopping=false;authCompleted=false;geminiCodeRequired=false;auth=null;}instance=null;super.onDestroy();
    }
}
; then echo 'Codex login status: pronto para autenticar'; exit 0; fi; "+
            "echo \"Codex login status falhou (codigo $rc)\"; exit 4");
        try{
            Future<?> output=IO.submit(()->drain(p,"[Codex auth preflight]"));
            if(!p.waitFor(35,TimeUnit.SECONDS)){terminate(p);return false;}
            output.get(5,TimeUnit.SECONDS);
            return p.exitValue()==0;
        }finally{if(p.isAlive())terminate(p);}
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
            watchNetwork();
            stage("starting","Verificando Antigravity integrada ao APK...");
            try{installBundledAgy();}catch(Exception e){record("[Antigravity] Instalacao local falhou: "+e.getMessage());}
            if(closing)return;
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
                return new JSONObject().put("session",session).put("active",authActive).put("provider",provider).put("message",authMessage).put("mode",authMode).put("completed",authCompleted).put("stopping",authStopping).put("needsCode",authActive&&!authStopping&&geminiCodeRequired).put("url",authActive&&!authStopping?authUrl:"")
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
            case "agy-install":command=null;break; // local repair from signed APK
            case "agy":command="cd /opt/agentdesk/auth-work && /usr/local/bin/agy acp --login";break;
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
            authActive=true;authStopping=false;authCompleted=false;geminiCodeRequired=false;manualReady=false;pendingLogin=null;authMode=name;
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
            if("agy-install".equals(name)){
                synchronized(AUTH){if(generation!=session||authStopping)return;authMessage="Verificando e extraindo Antigravity do APK...";}
                installBundledAgy();
                if(!probeAgy())throw new IOException("Falha ao executar Antigravity instalada.");
                outcome="Antigravity instalada. Toque em Entrar para conectar sua conta Google.";
                return;
            }
            refreshGuestDns();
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
            synchronized(AUTH){if(generation==session&&!authStopping&&code==0)authCompleted=true;}
            if(name.startsWith("gemini")){
                boolean saved=geminiCredentialsSaved();
                if(saved&&("gemini".equals(name)?confirmed&&code==0:manualReady||code==0))outcome="Credencial Google salva. A conta sera atualizada automaticamente.";
                else outcome="Login Google nao confirmado (codigo "+code+"). Tente novamente ou use a alternativa manual.";
                record("[auth] "+name+" terminou: codigo "+code+", credencial="+saved+", confirmacao CLI="+confirmed);
            }else if("agy".equals(name)){
                outcome=code==0?"Autorizacao encerrada. Verificando se a sessao foi realmente salva...":"Autorizacao Google nao concluida (codigo "+code+").";
                record("[auth] agy encerrou: codigo "+code+"; verificacao independente necessaria.");
            }else{
                outcome="agy-install".equals(name)?(code==0?"Antigravity instalada. Toque em Entrar para conectar a conta Google.":"Instalacao nao concluida (codigo "+code+"). Consulte a saida."):(code==0?"Autorizacao concluida. Atualizando conta...":"Autorizacao nao concluida (codigo "+code+"). Tente novamente.");
                record("[auth] "+name+" terminou: codigo "+code);
            }
        }catch(Exception e){
            outcome="agy-install".equals(name)?"Instalacao local falhou. Consulte o diagnostico do motor.":"Falha na autorizacao. Tente novamente.";
            record("[auth] Falha "+name+": "+e.getClass().getSimpleName()+("agy-install".equals(name)?" — "+e.getMessage():""));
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
        closing=true;if(networkCallback!=null){try{getSystemService(ConnectivityManager.class).unregisterNetworkCallback(networkCallback);}catch(Exception ignored){}networkCallback=null;}synchronized(AUTH){pendingLogin=null;authStopping=true;session++;authUrl="";}if(auth!=null)auth.destroyForcibly();if(probe!=null)probe.destroyForcibly();if(motor!=null)motor.destroyForcibly();releaseWake();
        phase="idle";message="Motor parado.";synchronized(AUTH){authActive=false;authStopping=false;authCompleted=false;geminiCodeRequired=false;auth=null;}instance=null;super.onDestroy();
    }
}
