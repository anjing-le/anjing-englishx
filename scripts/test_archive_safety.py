import io,pathlib,sys,tarfile,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'))
from archive_metadata import extract_metadata
class Tests(unittest.TestCase):
    def archive(self,linkname,kind=tarfile.LNKTYPE):
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w') as tar:
            item=tarfile.TarInfo('a/data.json');item.size=3;tar.addfile(item,io.BytesIO(b'abc'))
            link=tarfile.TarInfo('b/data.json');link.type=kind;link.linkname=linkname;tar.addfile(link)
        data.seek(0);return tarfile.open(fileobj=data)
    def test_internal_hardlinks_are_restored(self):
        with tempfile.TemporaryDirectory() as td,self.archive('a/data.json') as tar:
            extract_metadata(tar,td);a=pathlib.Path(td)/'a/data.json';b=pathlib.Path(td)/'b/data.json'
            self.assertEqual(a.read_bytes(),b.read_bytes());self.assertEqual(a.stat().st_ino,b.stat().st_ino)
    def test_external_links_and_symlinks_are_rejected(self):
        for target,kind in [('../outside',tarfile.LNKTYPE),('/outside',tarfile.LNKTYPE),('a/data.json',tarfile.SYMTYPE)]:
            with tempfile.TemporaryDirectory() as td,self.archive(target,kind) as tar:
                with self.assertRaises(RuntimeError):extract_metadata(tar,td)
if __name__=='__main__':unittest.main()
