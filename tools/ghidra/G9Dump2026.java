// 2026: sweep app zone, analyzeAll, full annotated dump.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.scalar.Scalar;
import ghidra.program.model.symbol.*;
import java.io.*;

public class G9Dump2026 extends GhidraScript {
    long BASE=0x1dfc000L, APP_LO=0x1e00000L, APP_HI=0x1e3b000L, STR_LO=0x1e2e000L, STR_HI=0x1e3b000L;
    String rd(long va){try{StringBuilder s=new StringBuilder();Address a=toAddr(va);
        for(int i=0;i<90;i++){int b=getByte(a.add(i))&0xff;if(b==0)break;
            if(b==0x0a)s.append("\\n");else if(b==0x0d)s.append("\\r");else if(b==0x1b)s.append("\\e");
            else if(b<0x20||b>=0x7f)s.append('.');else s.append((char)b);}return s.toString();}catch(Exception e){return "?";}}
    public void run() throws Exception {
        for(long off=0x4000;off<0x3f000;off+=2){Address a=toAddr(BASE+off);
            if(getInstructionAt(a)!=null||getDataAt(a)!=null)continue;
            try{disassemble(a);}catch(Exception e){}}
        try{analyzeAll(currentProgram);}catch(Exception e){}
        PrintWriter out=new PrintWriter(new BufferedWriter(new FileWriter("/mnt/c/g9/legion-g9_2026-firmware/tools/g9_2026_full.txt")));
        out.println("# 2026 base 0x1dfc000 instrs="+currentProgram.getListing().getNumInstructions()+" funcs="+currentProgram.getFunctionManager().getFunctionCount());
        InstructionIterator it=currentProgram.getListing().getInstructions(true);
        FunctionManager fm=currentProgram.getFunctionManager(); long cf=-1;
        while(it.hasNext()){Instruction ins=it.next(); long o=ins.getAddress().getOffset();
            Function f=fm.getFunctionContaining(ins.getAddress()); long fe=f!=null?f.getEntryPoint().getOffset():-1;
            if(fe!=cf){cf=fe;out.println(String.format("\n=FUNC 0x%07x=",fe));}
            StringBuilder s=new StringBuilder();
            for(int opi=0;opi<ins.getNumOperands();opi++)for(Object ob:ins.getOpObjects(opi))
                if(ob instanceof Scalar){long v=((Scalar)ob).getUnsignedValue();
                    if(v>=STR_LO&&v<STR_HI)s.append("  ;\""+rd(v)+"\"");}
            for(Reference r:ins.getReferencesFrom()){long v=r.getToAddress().getOffset();
                if(v>=STR_LO&&v<STR_HI)s.append("  ;R\""+rd(v)+"\"");
                else if(ins.getFlowType().isCall()&&v>=APP_LO&&v<0x2200000L)s.append("  ;call->0x"+Long.toHexString(v));}
            out.println(String.format("0x%07x %-32s%s",o,ins.toString(),s.toString()));
        }
        out.println("# done"); out.close(); println("G9Dump2026 done");
    }
}
