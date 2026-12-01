// Disassemble the decrypted G9 bootloader (loader zone) at base 0x1df8000, dump with string refs.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.scalar.Scalar;
import ghidra.program.model.symbol.*;
import java.io.*;

public class G9Loader extends GhidraScript {
    long LDR_LO=0x1df8020L, LDR_HI=0x1dfb700L, STR_LO=0x1dfb280L, STR_HI=0x1dfb700L;
    String readStr(long va){ try{StringBuilder sb=new StringBuilder();Address a=toAddr(va);
        for(int i=0;i<80;i++){int b=getByte(a.add(i))&0xff;if(b==0)break;
            if(b==0x0a)sb.append("\\n");else if(b==0x0d)sb.append("\\r");else if(b==0x1b)sb.append("\\e");
            else if(b<0x20||b>=0x7f)sb.append('.');else sb.append((char)b);}return sb.toString();}catch(Exception e){return "?";}}
    public void run() throws Exception {
        PrintWriter out=new PrintWriter(new BufferedWriter(new FileWriter("/mnt/c/g9/legion-g9_2026-firmware/tools/g9_loader.txt")));
        int n=0;
        for(long a=LDR_LO;a<LDR_HI;a+=2){Address ad=toAddr(a);
            if(getInstructionAt(ad)!=null||getDataAt(ad)!=null) continue;
            try{ if(disassemble(ad)) n++; }catch(Exception e){}}
        try{ analyzeAll(currentProgram);}catch(Exception e){out.println("# analyze err "+e);}
        out.println("# loader sweep seeded "+n+"; base 0x1df8000; strings @0x1dfb280+");
        AddressSet set=new AddressSet(toAddr(LDR_LO),toAddr(LDR_HI-1));
        InstructionIterator it=currentProgram.getListing().getInstructions(set,true);
        FunctionManager fm=currentProgram.getFunctionManager(); long cf=-1;
        while(it.hasNext()){Instruction ins=it.next(); long off=ins.getAddress().getOffset();
            Function f=fm.getFunctionContaining(ins.getAddress()); long fe=f!=null?f.getEntryPoint().getOffset():-1;
            if(fe!=cf){cf=fe; out.println(String.format("\n=FUNC 0x%07x=",fe));}
            StringBuilder s=new StringBuilder();
            for(int opi=0;opi<ins.getNumOperands();opi++) for(Object o:ins.getOpObjects(opi))
                if(o instanceof Scalar){long v=((Scalar)o).getUnsignedValue();
                    if(v>=STR_LO&&v<STR_HI)s.append("  ;\""+readStr(v)+"\"");
                    else if(v>=0x1df8000L&&v<0x1e3c000L)s.append("  ;=0x"+Long.toHexString(v));}
            for(Reference r:ins.getReferencesFrom()){long v=r.getToAddress().getOffset();
                if(v>=STR_LO&&v<STR_HI)s.append("  ;R\""+readStr(v)+"\"");
                else if(ins.getFlowType().isCall())s.append("  ;call->0x"+Long.toHexString(v));}
            out.println(String.format("0x%07x %-30s%s",off,ins.toString(),s.toString()));
        }
        out.println("\n# done loader instrs="+currentProgram.getListing().getNumInstructions());
        out.close(); println("G9Loader done");
    }
}
