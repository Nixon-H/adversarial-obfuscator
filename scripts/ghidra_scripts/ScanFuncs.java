import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.List;

public class ScanFuncs extends GhidraScript {

    // LA-603: hand-built JSON was interpolated with incomplete escaping --
    // quotes, backslashes and control characters in function/symbol names,
    // needles, or string-hit samples corrupt the report into invalid JSON.
    // Every string that reaches the report passes through this escaper:
    // the two escapable specials, the five named control escapes, and
    // backslash-u00XX form for everything outside printable ASCII.
    static String esc(String s) {
        if (s == null) return "";
        StringBuilder out = new StringBuilder(s.length() + 16);
        for (int i = 0; i < s.length(); i++) {
            char ch = s.charAt(i);
            switch (ch) {
                case '"':  out.append("\\\""); break;
                case '\\': out.append("\\\\"); break;
                case '\n': out.append("\\n"); break;
                case '\r': out.append("\\r"); break;
                case '\t': out.append("\\t"); break;
                case '\b': out.append("\\b"); break;
                case '\f': out.append("\\f"); break;
                default:
                    if (ch < 32 || ch > 126) {
                        out.append(String.format("\\u%04x", (int) ch));
                    } else {
                        out.append(ch);
                    }
            }
        }
        return out.toString();
    }

    public void run() throws Exception {
        String outPath = getScriptArgs().length > 0 ? getScriptArgs()[0] : "/tmp/scan.json";
        FunctionManager fm = currentProgram.getFunctionManager();
        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        List<String> hits = new ArrayList<String>();
        List<String> evidenceFiles = new ArrayList<String>();
        for (Function f : fm.getFunctions(true)) {
            DecompileResults res = di.decompileFunction(f, 60, monitor);
            if (res != null && res.decompileCompleted()) {
                String code = res.getDecompiledFunction().getC();
                String low = code.toLowerCase();
                if (low.contains("keystream") || low.contains("seal") || low.contains("secret") || low.contains("hidden") || low.contains("vector")) {
                    hits.add(f.getName() + " @ " + f.getEntryPoint() + " size=" + f.getBody().getNumAddresses());
                    // LA-603: this comment promised per-hit decompiled
                    // evidence that was never written.  The decompiled C
                    // now lands beside the report, one file per hit, with
                    // the file list recorded in the JSON.
                    String safe = f.getName().replaceAll("[^A-Za-z0-9_.-]", "_");
                    String cPath = outPath + "." + safe + ".c";
                    PrintWriter cw = new PrintWriter(cPath, "UTF-8");
                    cw.print(code);
                    cw.close();
                    evidenceFiles.add(cPath);
                }
            }
        }
        di.dispose();
        PrintWriter pw = new PrintWriter(outPath, "UTF-8");
        pw.println("{ \"hits\": [");
        for (int i=0;i<hits.size();i++){ if(i>0) pw.println(","); pw.print("\""+esc(hits.get(i))+"\""); }
        pw.println("],");
        pw.println("\"evidence_files\": [");
        for (int i=0;i<evidenceFiles.size();i++){ if(i>0) pw.println(","); pw.print("\""+esc(evidenceFiles.get(i))+"\""); }
        pw.println("] }");
        pw.close();
        println("WROTE "+outPath+" hits="+hits.size());
    }
}
