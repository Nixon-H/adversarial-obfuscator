// Ghidra headless post-script: decompile a named function and report what is
// recoverable. Used to answer "can a binary-analysis tool reconstruct the
// native enforcement semantics?" with evidence rather than assertion.
//
// Usage (from analyzeHeadless):
//   -postScript DecompileProbe.java <out.json> <symbol-substring>
//
// Writes JSON: whether the symbol was found, its size, the decompiled text,
// and which syscall-ish terms appear in it.
//@category XERJ

import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import ghidra.program.model.symbol.Symbol;
import ghidra.program.model.symbol.SymbolIterator;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.List;

public class DecompileProbe extends GhidraScript {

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


    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        String outPath = args.length > 0 ? args[0] : "/tmp/ghidra_probe.json";
        String target = args.length > 1 ? args[1] : "nx_apply_protections";

        FunctionManager fm = currentProgram.getFunctionManager();
        Function fn = null;
        // LA-602: the pre-fix accepted the FIRST function whose name merely
        // contained the target substring -- a similarly-named helper could
        // be analyzed instead of the enforcement entrypoint, and the report
        // carried no signal about which happened.  Exact matches now win;
        // a substring-only match is still used but reported honestly as
        // approximate rather than as the entrypoint.
        String matchKind = "none";
        for (Function f : fm.getFunctions(true)) {
            if (f.getName().equals(target)) {
                fn = f;
                matchKind = "exact";
                break;
            }
        }
        if (fn == null) {
            for (Function f : fm.getFunctions(true)) {
                if (f.getName().contains(target)) {
                    fn = f;
                    matchKind = "substring_approximate";
                    break;
                }
            }
        }

        StringBuilder sb = new StringBuilder();
        sb.append("{\n");

        int funcCount = 0;
        for (Function f : fm.getFunctions(true)) {
            funcCount++;
        }
        sb.append("  \"functions_total\": ").append(funcCount).append(",\n");

        List<String> exported = new ArrayList<String>();
        SymbolIterator syms = currentProgram.getSymbolTable().getAllSymbols(true);
        while (syms.hasNext()) {
            Symbol s = syms.next();
            if (s.isExternalEntryPoint()) {
                exported.add(s.getName());
            }
        }
        sb.append("  \"exported_symbols\": [");
        for (int i = 0; i < exported.size(); i++) {
            if (i > 0) sb.append(", ");
            sb.append("\"").append(esc(exported.get(i))).append("\"");
        }
        sb.append("],\n");

        if (fn == null) {
            sb.append("  \"target\": \"").append(esc(target)).append("\",\n");
            sb.append("  \"found\": false\n");
        } else {
            sb.append("  \"target\": \"").append(esc(fn.getName())).append("\",\n");
            sb.append("  \"found\": true,\n");
            sb.append("  \"match_kind\": \"").append(matchKind).append("\",\n");
            sb.append("  \"entry\": \"").append(fn.getEntryPoint()).append("\",\n");
            sb.append("  \"body_size\": ").append(fn.getBody().getNumAddresses()).append(",\n");

            DecompInterface di = new DecompInterface();
            di.openProgram(currentProgram);
            DecompileResults res = di.decompileFunction(fn, 120, monitor);
            if (res != null && res.decompileCompleted()) {
                String code = res.getDecompiledFunction().getC();
                String lower = code.toLowerCase();
                String[] probes = {
                    "prctl", "rlimit", "setrlimit", "getrlimit",
                    "sigaction", "signal", "exit", "137", "syscall"
                };
                sb.append("  \"decompiled_chars\": ").append(code.length()).append(",\n");
                sb.append("  \"semantic_probes\": {");
                for (int i = 0; i < probes.length; i++) {
                    if (i > 0) sb.append(", ");
                    sb.append("\"").append(probes[i]).append("\": ")
                      .append(lower.contains(probes[i]));
                }
                sb.append("},\n");
                // LA-602: lexical probes above measure TEXTUAL occurrence
                // anywhere in the decompiled output (comments, identifiers,
                // constants) -- not enforcement behavior.  Real evidence is
                // the call graph: which functions this one actually CALLS.
                // Both are now reported with honest type labels; consumers
                // must not read lexical hits as behavioral presence.
                java.util.Set<Function> called = fn.getCalledFunctions(monitor);
                StringBuilder callNames = new StringBuilder();
                boolean first = true;
                for (Function cf : called) {
                    if (!first) callNames.append(" ");
                    callNames.append(cf.getName());
                    first = false;
                }
                sb.append("  \"called_functions\": \"").append(esc(callNames.toString())).append("\",\n");
                sb.append("  \"called_syscall_primitives\": {");
                String[] syscallNames = {"prctl", "rlimit", "setrlimit", "getrlimit",
                                          "sigaction", "signal", "exit", "syscall"};
                for (int i = 0; i < syscallNames.length; i++) {
                    if (i > 0) sb.append(", ");
                    boolean present = false;
                    for (Function cf : called) {
                        if (cf.getName().toLowerCase().contains(syscallNames[i])) {
                            present = true;
                            break;
                        }
                    }
                    sb.append("\"").append(syscallNames[i]).append("\": ").append(present);
                }
                sb.append("},\n");
                sb.append("  \"probe_evidence_note\": \"lexical probes are textual-occurrence only; called_syscall_primitives are call-graph evidence\",\n");
                // LA-603: the ad-hoc replace chain dropped carriage
                // returns entirely (data loss in the evidence) and left
                // other control characters raw, which is invalid JSON.
                sb.append("  \"decompiled\": \"").append(esc(code)).append("\"\n");
            } else {
                sb.append("  \"decompile_failed\": true\n");
            }
            di.dispose();
        }
        sb.append("}\n");

        PrintWriter pw = new PrintWriter(outPath, "UTF-8");
        pw.print(sb.toString());
        pw.close();
        println("WROTE " + outPath);
    }
}
