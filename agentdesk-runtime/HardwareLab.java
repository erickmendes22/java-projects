package com.agentdesk.mobile;
import android.content.*;
import android.os.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import org.json.*;
import java.util.concurrent.atomic.AtomicBoolean;

final class HardwareLab {
    private static final AtomicBoolean busy=new AtomicBoolean();
    private static final boolean loaded;
    static{boolean ok;try{System.loadLibrary("agentdesk_lab");ok=true;}catch(UnsatisfiedLinkError e){ok=false;}loaded=ok;}
    private static native String nativeRun(String kind);
    static JSONObject thermal(Context ctx)throws Exception{
        PowerManager p=ctx.getSystemService(PowerManager.class);
        Intent battery=ctx.registerReceiver(null,new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        JSONObject r=new JSONObject().put("thermal",Build.VERSION.SDK_INT>=29?p.getCurrentThermalStatus():-1);
        if(battery!=null){int v=battery.getIntExtra(BatteryManager.EXTRA_TEMPERATURE,Integer.MIN_VALUE);if(v!=Integer.MIN_VALUE)r.put("battery_c",v/10.0);}
        return r.put("elapsed_ms",SystemClock.elapsedRealtime()).put("abi",Build.SUPPORTED_ABIS[0]);
    }
    // Files shared only with the app-private Linux guest. Commands are enumerated, never shell.
    static void serve(Context ctx,File data,java.util.function.BooleanSupplier stopped){
        File dir=new File(data,"hardware");dir.mkdirs();
        while(!stopped.getAsBoolean()){
            try{
                atomic(new File(dir,"thermal.json"),thermal(ctx).toString());
                File[] requests=dir.listFiles((d,n)->n.matches("[a-f0-9]{32}\\.request"));
                if(requests!=null)for(File req:requests){
                    String id=req.getName().substring(0,32);File dest=new File(dir,id+".result");
                    JSONObject result;
                    try{
                        if(Files.isSymbolicLink(req.toPath())||req.length()>256)throw new IOException("Invalid request");
                        String kind=new String(Files.readAllBytes(req.toPath()),StandardCharsets.UTF_8).trim();
                        if(!kind.equals("cpu")&&!kind.equals("gpu"))throw new IOException("Unsupported test");
                        if(!loaded)throw new IOException("Native lab unavailable");
                        if(!busy.compareAndSet(false,true))throw new IOException("Native lab busy");
                        try{JSONObject before=thermal(ctx);result=new JSONObject(nativeRun(kind));result.put("before",before).put("after",thermal(ctx));}
                        finally{busy.set(false);}
                    }catch(Exception e){result=new JSONObject().put("error",e.getMessage());}
                    atomic(dest,result.toString());req.delete();
                }
                Thread.sleep(500);
            }catch(Exception e){try{Thread.sleep(1000);}catch(InterruptedException stop){return;}}
        }
    }
    private static void atomic(File dest,String text)throws IOException{
        File temp=File.createTempFile("sample-",".tmp",dest.getParentFile());
        Files.write(temp.toPath(),text.getBytes(StandardCharsets.UTF_8));
        Files.move(temp.toPath(),dest.toPath(),StandardCopyOption.REPLACE_EXISTING,StandardCopyOption.ATOMIC_MOVE);
    }
}
