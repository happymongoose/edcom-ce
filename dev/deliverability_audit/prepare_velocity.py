"""Assemble dependency-free probes from unchanged production source.

Only external dependencies are stubbed. Actual event buffering, complaint parsing
and HTTP handler bodies are copied byte-for-byte. This is a focused logic probe,
not an end-to-end Velocity build or real SMTP acceptance.
"""
from pathlib import Path
import shutil
import sys

root,output=map(Path,sys.argv[1:])
source=root/"velocity/sender"
output.mkdir(parents=True,exist_ok=True)
for name in ("events.go","bounce.go"):
    shutil.copyfile(source/name,output/name)
text=(source/"main.go").read_text()
start=text.index("func (e *eventHandler) ServeHTTP(")
end=text.index("\n}\n",start)+3
(output/"handler.go").write_text('package sender\nimport("fmt";"net/http";"net/url";"regexp";"strings";"io/ioutil")\n'+text[start:end])
# regexp is supplied by the shared fixture; the handler does not need it.
p=output/"handler.go"
p.write_text(p.read_text().replace(';"regexp"',''))
fixture=Path(__file__).parent
shutil.copyfile(fixture/"velocity_stubs.txt",output/"stubs.go")
shutil.copyfile(fixture/"velocity_probe_test.txt",output/"audit_test.go")
(output/"go.mod").write_text("module deliverability-audit\n\ngo 1.20\n")
headers=text[text.index("entry.dkimsign.Headers ="):].split("\n",1)[0].lower()
print("DKIM covers List-Unsubscribe-Post:",'"list-unsubscribe-post"' in headers)
