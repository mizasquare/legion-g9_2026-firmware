// Comprehensive pass: linear-sweep disassemble app zone, analyzeAll for refs, dump key regions + string xrefs.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import ghidra.program.model.scalar.Scalar;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.util.*;

public class G9Dump2 extends GhidraScript {
    long BASE = 0x1dfc000L;
    long APP_LO = 0x1e00000L, APP_HI = 0x1e3c000L;
    long STR_LO = 0x1e2e000L, STR_HI = 0x1e3c000L;
    PrintWriter out;

    String readStr(long va) {
        try { StringBuilder sb=new StringBuilder(); Address a=toAddr(va);
            for(int i=0;i<90;i++){int b=getByte(a.add(i))&0xff; if(b==0)break;
                if(b==0x0a)sb.append("\\n"); else if(b==0x0d)sb.append("\\r"); else if(b==0x1b)sb.append("\\e");
                else if(b<0x20||b>=0x7f)sb.append('.'); else sb.append((char)b);} return sb.toString();
        } catch(Exception e){return "?";}
    }
    String annot(Instruction ins){
        StringBuilder s=new StringBuilder();
        for(int opi=0;opi<ins.getNumOperands();opi++)
            for(Object o:ins.getOpObjects(opi))
                if(o instanceof Scalar){long v=((Scalar)o).getUnsignedValue();
                    if(v>=STR_LO&&v<STR_HI)s.append("  ; \""+readStr(v)+"\"");
                    else if(v>=APP_LO&&v<APP_HI)s.append("  ; ->0x"+Long.toHexString(v));}
        // also resolved refs (base+offset) from analysis
        for(Reference r:ins.getReferencesFrom()){
            long v=r.getToAddress().getOffset();
            if(v>=STR_LO&&v<STR_HI)s.append("  ;R\""+readStr(v)+"\"");
        }
        return s.toString();
    }
    void dumpFunc(long fo){
        Function f=getFunctionAt(toAddr(fo)); if(f==null){out.println("  (no func @ 0x"+Long.toHexString(fo)+")");return;}
        out.println("\n----- func @ 0x"+Long.toHexString(fo)+" size="+f.getBody().getNumAddresses()+" -----");
        InstructionIterator it=currentProgram.getListing().getInstructions(f.getBody(),true);
        while(it.hasNext()){Instruction ins=it.next();
            out.println(String.format("0x%07x  %-34s%s",ins.getAddress().getOffset(),ins.toString(),annot(ins)));}
    }
    void dumpRange(long lo,long hi){
        AddressSet set=new AddressSet(toAddr(lo),toAddr(hi-1));
        InstructionIterator it=currentProgram.getListing().getInstructions(set,true);
        while(it.hasNext()){Instruction ins=it.next();
            out.println(String.format("0x%07x  %-34s%s",ins.getAddress().getOffset(),ins.toString(),annot(ins)));}
    }

    public void run() throws Exception {
        out=new PrintWriter(new FileWriter("/mnt/c/g9/legion-g9_2026-firmware/tools/g9_disasm2.txt"));
        // Phase 1: linear sweep disassemble
        int seeded=0;
        for(long off=0x4000; off<0x3c000; off+=2){
            Address a=toAddr(BASE+off);
            if(getInstructionAt(a)!=null) continue;
            if(getDataAt(a)!=null) continue;
            try{ if(disassemble(a)) seeded++; }catch(Exception e){}
        }
        out.println("# linear sweep seeded ~"+seeded+" points; instrs="+currentProgram.getListing().getNumInstructions());
        // create functions at call targets
        monitor.setMessage("analyze");
        try{ analyzeAll(currentProgram); }catch(Exception e){ out.println("# analyzeAll err: "+e); }
        out.println("# after analyzeAll instrs="+currentProgram.getListing().getNumInstructions()+" funcs="+currentProgram.getFunctionManager().getFunctionCount());

        // Phase 2: wanted strings -> references
        long[] wanted={0x1dff76dL,0x1e31471L,0x1e3077cL,0x1e30a38L,0x1e33b83L,0x1e2fbacL,0x1e303c0L,0x1e308adL,
                       0x1e333bbL,0x1e316d7L,0x1e33f50L,0x1e33f30L,0x1e3207eL,0x1e3153eL,0x1e30e60L,0x1e3477cL,
                       0x1e30794L,0x1e2fd99L,0x1e30d20L,0x1e34040L,0x1e31471L,0x1e2fbd2L,0x1e2fdc2L,0x1e33de0L,
                       0x1e33c4eL,0x1e346d9L,0x1e3479cL,0x1e31539L,0x1e30040L};
        out.println("\n==================== WANTED STRING XREFS ====================");
        Set<Long> funcsToDump=new LinkedHashSet<>();
        for(long w:wanted){
            Address sa=toAddr(w);
            ReferenceIterator ri=currentProgram.getReferenceManager().getReferencesTo(sa);
            List<String> hits=new ArrayList<>();
            while(ri.hasNext()){Reference r=ri.next(); Address from=r.getFromAddress();
                Function cf=getFunctionContaining(from);
                hits.add("    from 0x"+Long.toHexString(from.getOffset())+(cf!=null?" in func 0x"+Long.toHexString(cf.getEntryPoint().getOffset()):" (no func)"));
                if(cf!=null) funcsToDump.add(cf.getEntryPoint().getOffset());}
            out.println("\"" + readStr(w) + "\" @0x"+Long.toHexString(w)+"  refs="+hits.size());
            for(String h:hits) out.println(h);
        }

        // Phase 3: dump functions of interest
        out.println("\n==================== FUNC: wkup_hold region (containing 0x1e07e54) ====================");
        Function wf=getFunctionContaining(toAddr(0x1e07e54L));
        if(wf!=null) dumpFunc(wf.getEntryPoint().getOffset()); else { out.println("# no func; raw range 0x1e07d00-0x1e08100"); dumpRange(0x1e07d00L,0x1e08100L); }

        out.println("\n==================== FUNC: big key handler 0x1e198e0 ====================");
        dumpFunc(0x1e198e0L);

        out.println("\n==================== FUNCS referencing wanted strings ====================");
        for(long fo:funcsToDump) dumpFunc(fo);

        out.println("\n# done");
        out.close(); println("G9Dump2 done");
    }
}
