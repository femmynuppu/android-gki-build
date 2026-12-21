import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"build-helpers"))
from header_order import align


class IncludeOrderTests(unittest.TestCase):
    def test_context_only(self):
        old = "#include <linux/uaccess.h>\n\n#include <asm/unaligned.h>\n"
        extra = "#ifdef CONFIG_TEST\n#include <linux/test.h>\n#endif\n"
        source = old.replace("\n\n","\n"+extra+"\n")
        patch = ("--- a/fs/readdir.c\n+++ b/fs/readdir.c\n@@ -1,3 +1,4 @@\n"
                 " #include <linux/uaccess.h>\n+#include <linux/trace.h>\n \n #include <asm/unaligned.h>\n")
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp)
            dest=root/"fs/readdir.c"
            dest.parent.mkdir()
            dest.write_text(old)
            self.assertEqual(align(patch,root),patch)
            dest.write_text(source)
            adjusted=align(patch,root)
            self.assertIn("@@ -1,6 +1,7 @@",adjusted)
            self.assertEqual([s for s in patch.splitlines() if s.startswith(("+","-"))],
                             [s for s in adjusted.splitlines() if s.startswith(("+","-"))])
            self.assertEqual(dest.read_text(),source)
            self.assertEqual(align(adjusted,root),adjusted)
