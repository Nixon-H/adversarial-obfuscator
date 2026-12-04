// Ghidra headless decompilation export — durable harness (2026-12-04).
// Exports per-function decompilation for measurement comparison.
// Usage: analyzeHeadless <projdir> <projname> -import <binary> -postscript DecompileExport.java <outfile>
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import java.io.FileWriter;
import java.io.PrintWriter;

public class DecompileExport extends GhidraScript {
    @Override
    public void run() throws Exception {
        String outPath = getScriptArgs()[0];
        PrintWriter out = new PrintWriter(new FileWriter(outPath));
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        FunctionIterator funcs = currentProgram.getFunctionManager().getFunctions(true);
        int count = 0;
        while (funcs.hasNext()) {
            Function f = funcs.next();
            if (f.isExternal() || f.isThunk()) continue;
            DecompileResults res = ifc.decompileFunction(f, 30, monitor);
            out.println("=== FUNCTION " + f.getName() + " @ " + f.getEntryPoint() + " ===");
            if (res.decompileCompleted()) {
                out.println(res.getDecompiledFunction().getC());
            } else {
                out.println("[decompile failed: " + res.getErrorMessage() + "]");
            }
            count++;
        }
        out.close();
        println("exported " + count + " functions");
    }
}
