// Ghidra headless survey: is the PAYLOAD recoverable from the shipped blob?
//
// Symbol counts do not answer this -- strip can remove every name while
// leaving every instruction. So this decompiles the largest functions (where
// payload logic lives) and looks for caller-supplied needles: payload
// identifiers and literals that must NOT be visible.
//
// Usage (from analyzeHeadless):
//   -postScript BigFnSurvey.java <out.json> "<needle1;needle2;...>"
//
//@category XERJ

import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.DataIterator;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import ghidra.program.model.listing.Listing;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

public class BigFnSurvey extends GhidraScript {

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
        String outPath = args.length > 0 ? args[0] : "/tmp/bigfn.json";
        String needlesArg = args.length > 1 ? args[1] : "";

        FunctionManager fm = currentProgram.getFunctionManager();
        List<Function> all = new ArrayList<Function>();
        for (Function f : fm.getFunctions(true)) {
            all.add(f);
        }
        Collections.sort(all, new Comparator<Function>() {
            public int compare(Function a, Function b) {
                return Long.compare(b.getBody().getNumAddresses(),
                                    a.getBody().getNumAddresses());
            }
        });

        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);

        StringBuilder sb = new StringBuilder();
        sb.append("{\n");
        sb.append("  \"decompiled_top\": [");
        int done = 0, withNeedle = 0;
        StringBuilder hits = new StringBuilder();
        // LA-601: the pre-fix decompiled at most the 8 largest functions
        // of 200+ addresses -- payload logic split across small functions
        // was structurally outside the measurement while the report read
        // as a recoverability survey.  Every function is now decompiled
        // regardless of size, and the report carries explicit coverage
        // metrics so the measurement scope is part of the evidence.
        long totalFns = all.size();
        long totalBytes = 0, coveredBytes = 0;
        for (Function f : all) totalBytes += f.getBody().getNumAddresses();
        for (Function f : all) {
            long sz = f.getBody().getNumAddresses();
            DecompileResults r = di.decompileFunction(f, 90, monitor);
            if (r == null || !r.decompileCompleted()) continue;
            coveredBytes += sz;
            String c = r.getDecompiledFunction().getC();
            if (done > 0) sb.append(",");
            sb.append("\n    {\"name\": \"").append(esc(f.getName()))
              .append("\", \"bytes\": ").append(sz)
              .append(", \"chars\": ").append(c.length());
            // SEMANTIC EVIDENCE (review register, P1): the earlier survey
            // recorded only the CHARACTER COUNT, which made "how much C was
            // produced" auditable but "what does the decompiled logic look
            // like" a matter of trust. The first functions' decompiled text
            // is now written beside the counts (capped, JSON-escaped) so a
            // human reviewer can check the recoverability claim against the
            // actual output instead of a number.
            if (done < 3) {
                String capped = c;
                if (capped.length() > 20000) capped = capped.substring(0, 20000);
                // LA-603: the inline escaping duplicated here is the shared
                // esc() now (identical rules); the local variable was also
                // named `esc`, shadowing the method inside this block.
                sb.append(", \"c_code\": \"").append(esc(capped)).append("\"");
            }
            boolean hit = false;
            if (needlesArg != null && needlesArg.length() > 0) {
                for (String needle : needlesArg.split(";")) {
                    if (needle.length() == 0) continue;
                    if (c.contains(needle)) {
                        hit = true;
                        hits.append(needle).append(" ");
                    }
                }
            }
            sb.append(", \"needle_hit\": ").append(hit).append("}");
            if (hit) withNeedle++;
            done++;
        }
        di.dispose();
        sb.append("\n  ],\n");
        sb.append("  \"coverage_note\": \"all functions decompiled regardless of size; needle hits are substring matches indicating textual presence, not proof of payload recovery or non-recovery\",\n");
        sb.append("  \"functions_total\": ").append(totalFns).append(",\n");
        sb.append("  \"functions_decompiled\": ").append(done).append(",\n");
        sb.append("  \"bytes_covered_pct\": ").append(totalBytes == 0 ? 100.0 : (100.0 * coveredBytes / totalBytes)).append(",\n");
        sb.append("  \"top_n\": ").append(done).append(",\n");
        sb.append("  \"with_payload_needle\": ").append(withNeedle).append(",\n");
        sb.append("  \"needles_hit\": \"").append(esc(hits.toString())).append("\",\n");

        int stringHits = 0;
        StringBuilder sh = new StringBuilder();
        Listing listing = currentProgram.getListing();
        DataIterator it = listing.getDefinedData(true);
        while (it.hasNext()) {
            Object v = it.next().getValue();
            if (!(v instanceof String)) continue;
            String s = (String) v;
            for (String needle : needlesArg.split(";")) {
                if (needle.length() == 0) continue;
                if (s.contains(needle)) {
                    stringHits++;
                    if (sh.length() < 400) sh.append(s).append(" | ");
                }
            }
        }
        sb.append("  \"string_needle_hits\": ").append(stringHits).append(",\n");
        sb.append("  \"string_hits_sample\": \"")
          .append(esc(sh.toString()))
          .append("\"\n");
        sb.append("}\n");

        PrintWriter pw = new PrintWriter(outPath, "UTF-8");
        pw.print(sb.toString());
        pw.close();
        println("WROTE " + outPath);
    }
}
