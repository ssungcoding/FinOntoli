"""Run the official Protégé 5.6.9 release's OWL API/HermiT without installing GUI software.

Acquire the platform-independent ZIP from the official release:
https://github.com/protegeproject/protege-distribution/releases/tag/protege-5.6.9
Place it in data/ontology/tooling/protege-5.6.9.zip (ignored); invoke after the Python
builder. A JDK with source-file launcher support is needed only for this QA step.
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

SHA = "89aa0ae7530112228d8f2c552d593474d14ca619472f5cfd185f1e861728aa98"
HOME = Path(__file__).resolve().parents[1] / "data/ontology"
HARNESS = """
import java.io.File;
import org.semanticweb.owlapi.apibinding.OWLManager;
import org.semanticweb.owlapi.model.*;
import org.semanticweb.owlapi.profiles.*;
import org.semanticweb.owlapi.reasoner.*;
import org.semanticweb.HermiT.Reasoner;
class Verify {
 public static void main(String[] args) throws Exception {
   OWLOntologyManager manager = OWLManager.createOWLOntologyManager();
   OWLOntology ontology = manager.loadOntologyFromOntologyDocument(new File(args[0]));
   OWLProfileReport profile = new OWL2DLProfile().checkOntology(ontology);
   System.out.println("QA violations=" + profile.getViolations().size());
   System.out.println("QA axioms=" + ontology.getAxiomCount());
   System.out.println("QA individuals=" + ontology.getIndividualsInSignature().size());
   if (!profile.isInProfile()) throw new IllegalStateException("Not OWL 2 DL");
   if (!"parse".equals(args[1])) {
     OWLReasoner r = new Reasoner.ReasonerFactory().createReasoner(ontology);
     try {
       System.out.println("QA hermit_version=" + r.getReasonerVersion());
       boolean consistent = r.isConsistent();
       System.out.println("QA consistent=" + consistent);
       if (!consistent) throw new IllegalStateException("Inconsistent ontology");
       if ("classify".equals(args[1])) {
         r.precomputeInferences(InferenceType.CLASS_HIERARCHY);
         int unsat = r.getUnsatisfiableClasses().getEntitiesMinusBottom().size();
         System.out.println("QA unsatisfiable_named_classes=" + unsat);
         if(unsat != 0) throw new IllegalStateException("Unsatisfiable named classes");
       }
     } finally {r.dispose();}
   }
 }
}
"""


def unpack_classes(archive, scratch):
    with zipfile.ZipFile(archive) as z:
        jars = []
        for n in z.namelist():
            if not n.endswith(".jar") or not ("/bundles/" in n or n.endswith("/org.semanticweb.hermit-1.4.3.456.jar")):
                continue
            raw = z.read(n)
            jar = scratch / Path(n).name
            jar.write_bytes(raw)
            jars.append(str(jar))
            with zipfile.ZipFile(io.BytesIO(raw)) as nested:
                for inner in nested.namelist():
                    if inner.endswith(".jar"):
                        dst = scratch / (jar.stem + "_" + Path(inner).name)
                        dst.write_bytes(nested.read(inner))
                        jars.append(str(dst))
    return os.pathsep.join(jars)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dir",type=Path,default=HOME)
    p.add_argument("--archive",type=Path,default=HOME/"tooling/protege-5.6.9.zip")
    a=p.parse_args()
    if hashlib.sha256(a.archive.read_bytes()).hexdigest()!=SHA:
        raise SystemExit("The archive does not match the official SHA-256.")
    results = {}
    with tempfile.TemporaryDirectory(dir=a.dir) as tmp:
        work = Path(tmp)
        cp = unpack_classes(a.archive,work)
        java = work / "Verify.java"
        java.write_text(HARNESS,encoding="utf-8")
        logconf = work / "logback.xml"
        logconf.write_text('<configuration><root level="ERROR"/></configuration>',encoding="utf-8")
        for name, mode in [("finontoli_final_schema.ttl","classify"), ("finontoli_final.ttl","parse"), ("finontoli_final.owl","reason")]:
            output = subprocess.run(["java","-Xmx1800m","-Djava.awt.headless=true","-Dlogback.configurationFile="+str(logconf),
                     "-cp",cp,str(java),str(a.dir/name),mode],capture_output=True,text=True,timeout=240)
            if output.returncode:
                raise RuntimeError((output.stdout+"\n"+output.stderr)[-3000:])
            result = dict(re.findall(r"(?m)^QA ([a-z_]+)=([^\n]+)", output.stdout))
            if not result or result.get("violations")!="0":
                raise RuntimeError("No positive OWL profile confirmation for "+name)
            results[name] = result
            print(name, result, flush=True)
        if results["finontoli_final.ttl"]["axioms"]!=results["finontoli_final.owl"]["axioms"]:
            raise RuntimeError("Serializations have different axiom counts")
        manifest = {"release":"Protégé Desktop 5.6.9 platform-independent", "release_sha256":SHA,
                    "execution":"Headless on local computer, not graphical editor or full individual realization",
                    "results":results,
                    "file_sha256":{n:hashlib.sha256((a.dir/n).read_bytes()).hexdigest() for n in results}}
        target=work/"protege_validation.json"
        target.write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
        target.replace(a.dir/"protege_validation.json")


if __name__=="__main__":
    main()

