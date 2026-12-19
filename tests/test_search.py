"""Run the actual reader key handler without a browser dependency."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ReaderKeys(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Optional Node.js runtime unavailable")
    def test_search_shortcut(self):
        reader = Path(__file__).resolve().parents[1] / "quilt/static/app.js"
        script = r"""
        const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
        let press, focused = false, selected = false, opened = false;
        const query = { focus(){ focused = true }, select(){ selected = true } };
        const ctx = {query, historyDialog: {open:false}, matchMedia(){return {matches:true}},
            toggleMenu(on){ opened = on }, document:{ addEventListener(event,fn){ press=fn } }};
        const source = fs.readFileSync(process.argv[1],"utf8");
        vm.runInNewContext(source.slice(source.lastIndexOf('document.addEventListener("keydown"'),
            source.indexOf('window.addEventListener("hashchange"')),ctx);
        function check(data, expectFocus, expectSelection=false){
            let consumed = false;
            focused = selected = opened = false;
            press({key:"k", ctrlKey:true, target:{}, ...data, preventDefault(){consumed=true}});
            assert.deepEqual([consumed,focused,opened,selected],[expectFocus,expectFocus,expectFocus,expectSelection]);
        }
        check({},true,true);
        check({key:"K",target:query},true,true);
        check({key:"/",ctrlKey:false},true);
        check({key:"/",ctrlKey:false,shiftKey:true},true);
        check({key:"/",ctrlKey:false,target:query},false);
        for (const modifier of ["shiftKey","altKey","metaKey","isComposing"]) check({[modifier]:true},false);
        check({ctrlKey:false},false);
        ctx.historyDialog.open = true;
        check({},false);
        """
        subprocess.run(["node", "-e", script, str(reader)], check=True, timeout=10)
