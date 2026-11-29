import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys; sys.path.insert(0, (ROOT + ''))
import store
for v, want in (("", None), ("codes.html", None), ("http://8.229.180.109/codes.html", "http://8.229.180.109/"), ("http://8.229.180.109/bugs/codes.html", "http://8.229.180.109/bugs/"),
                ("http://8.229.180.109/bugs/", "http://8.229.180.109/bugs/"), ("https://x.dk", "https://x.dk/"), ("https://x.dk/codes.html?a=1#b", "https://x.dk/")):
    store.set_cfg("giftcodes_site_url", v); assert store.site_base() == want, (v, store.site_base())
print("site base ok")
