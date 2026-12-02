package com.agentdesk.mobile;

import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.*;

/** App-private file picker imports, separate from any Git checkout. */
final class AttachmentStore {
    static final long MAX_FILE=256L*1024*1024, MAX_TOTAL=1024L*1024*1024;
    static final int MAX_COUNT=16;
    private static final Object LOCK=new Object();
    private final File base;
    private final ContentResolver resolver;
    AttachmentStore(Context c){base=new File(c.getFilesDir(),"workspace/data/imports");resolver=c.getContentResolver();}
    private void ensureBase() throws IOException{
        if(!base.isDirectory()&&!base.mkdirs())throw new IOException("Nao foi possivel criar o diretorio de anexos.");
        if(Files.isSymbolicLink(base.toPath()))throw new IOException("Diretorio de anexos invalido.");
    }
    static List<Uri> uris(Intent i){
        LinkedHashSet<Uri> unique=new LinkedHashSet<>();
        if(i.getClipData()!=null)for(int n=0;n<i.getClipData().getItemCount();n++){Uri u=i.getClipData().getItemAt(n).getUri();if(u!=null)unique.add(u);}
        if(i.getData()!=null)unique.add(i.getData());
        return new ArrayList<>(unique);
    }
    private String displayName(Uri uri){
        try(Cursor c=resolver.query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){
            if(c!=null&&c.moveToFirst()&&!c.isNull(0)){
                String n=c.getString(0).replaceAll("[\\p{Cntrl}]"," ").trim();
                if(!n.isEmpty())return n.substring(0,Math.min(240,n.length()));
            }
        }catch(Exception ignored){}
        return "arquivo";
    }
    private static String storedName(String n){
        n=n.replaceAll("[^A-Za-z0-9_.-]","_");
        if(n.length()>100){int dot=n.lastIndexOf('.');String ext=dot>0&&n.length()-dot<=16?n.substring(dot):"";n=n.substring(0,80)+ext;}
        n=n.replaceFirst("^\\.+","");
        if(n.isEmpty()||n.equals("meta.json"))n="anexo-"+n;
        return n;
    }
    private JSONObject metadata(File dir)throws Exception{
        if(!dir.getName().matches("[a-f0-9]{32}")||Files.isSymbolicLink(dir.toPath()))return null;
        File meta=new File(dir,"meta.json");
        if(!meta.isFile()||Files.isSymbolicLink(meta.toPath())||meta.length()>16384)return null;
        JSONObject j=new JSONObject(new String(Files.readAllBytes(meta.toPath()),StandardCharsets.UTF_8));
        String stored=j.optString("stored");
        if(!stored.matches("[A-Za-z0-9_.-]{1,120}")||stored.equals(".")||stored.equals("..")||stored.equals("meta.json"))return null;
        File f=new File(dir,stored);
        if(!f.isFile()||Files.isSymbolicLink(f.toPath())||f.length()!=j.optLong("size",-1))return null;
        j.put("id",dir.getName());return j;
    }
    JSONArray list(){
        // Imports become visible only after an atomic directory rename.
        // Do not block the WebView's synchronous status poll on a large copy.
        JSONArray a=new JSONArray();File[] dirs=base.listFiles();
        if(dirs!=null){
            Arrays.sort(dirs,(x,y)->Long.compare(y.lastModified(),x.lastModified()));
            for(File d:dirs){try{JSONObject j=metadata(d);if(j!=null)a.put(j);}catch(Exception ignored){}}
        }
        return a;
    }
    JSONObject add(Uri uri)throws Exception{
        synchronized(LOCK){
            ensureBase();
            if(!"content".equals(uri.getScheme()))throw new IOException("Origem do arquivo nao suportada.");
            JSONArray existing=list();long used=0;
            for(int i=0;i<existing.length();i++)used+=existing.getJSONObject(i).optLong("size");
            if(existing.length()>=MAX_COUNT)throw new IOException("Remova anexos antigos antes de importar mais arquivos (16).");
            String original=displayName(uri),stored=storedName(original),id=UUID.randomUUID().toString().replace("-","");
            File staging=new File(base,"tmp-"+id),dest=new File(base,id);
            if(!staging.mkdir())throw new IOException("Nao foi possivel preparar o arquivo.");
            try{
                File output=new File(staging,stored);long total=0;
                try(InputStream in=resolver.openInputStream(uri);OutputStream out=new BufferedOutputStream(new FileOutputStream(output),65536)){
                    if(in==null)throw new IOException("Nao foi possivel abrir o arquivo selecionado.");
                    byte[] buf=new byte[65536];int n;
                    while((n=in.read(buf))!=-1){
                        if(Thread.currentThread().isInterrupted())throw new IOException("Importacao interrompida.");
                        total+=n;
                        if(total>MAX_FILE||used+total>MAX_TOTAL)throw new IOException("Limite: 256 MiB por arquivo e 1 GiB de anexos.");
                        if(base.getUsableSpace()<64L*1024*1024)throw new IOException("Espaco insuficiente no celular.");
                        out.write(buf,0,n);
                    }
                }
                String mime=resolver.getType(uri);if(mime==null)mime="application/octet-stream";
                JSONObject j=new JSONObject().put("id",id).put("name",original).put("stored",stored).put("size",total).put("mime",mime);
                try(OutputStream out=new FileOutputStream(new File(staging,"meta.json"))){out.write(j.toString().getBytes(StandardCharsets.UTF_8));}
                if(!staging.renameTo(dest))throw new IOException("Nao foi possivel salvar anexo.");
                return j;
            }finally{
                File[] left=staging.listFiles();if(left!=null)for(File f:left)f.delete();staging.delete();
            }
        }
    }
    void remove(String id)throws Exception{
        synchronized(LOCK){
            if(!id.matches("[a-f0-9]{32}"))throw new IOException("Anexo invalido.");
            File dir=new File(base,id);JSONObject j=metadata(dir);if(j==null)throw new IOException("Anexo nao encontrado.");
            File f=new File(dir,j.getString("stored"));
            if(!f.delete()||!new File(dir,"meta.json").delete()||!dir.delete())throw new IOException("Nao foi possivel remover anexo.");
        }
    }
}
