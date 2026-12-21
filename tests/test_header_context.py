from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-helpers"))
from patch_header_context import adjust


class HeaderTests(unittest.TestCase):
    def test_only_unavailable_context_is_adjusted(self):
        header = "#include <trace/hooks/blk.h>"
        patch = ("diff --git a/fs/namespace.c b/fs/namespace.c\n"
                 "@@ -1,3 +1,4 @@ section\n original\n " + header + "\n+" + header + "\n tail\n"
                 "@@ -20,2 +21,3 @@\n x\n+y\n z\n")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "fs").mkdir()
            p = root / "fs/namespace.c"
            p.write_text(header + "\n")
            self.assertEqual(adjust(patch, root), patch)
            p.write_text("original\ntail\n")
            expected = patch.replace("@@ -1,3 +1,4", "@@ -1,2 +1,3").replace(" " + header + "\n", "")
            self.assertEqual(adjust(patch, root), expected)
            self.assertEqual(adjust(expected, root), expected)
