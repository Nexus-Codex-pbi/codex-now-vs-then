"""Exercise the exact bundle including Power BI's category wildcard objects."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
import desk12_cases as D
import keep_bg_tests as K
import render

bundle=Path(sys.argv[1])
original = '--before' in sys.argv
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
    rig=K.Rig(browser,bundle)
    for mark in ('tapered','arrow','trail'):
        for mode, shade in [('dark','#101018'),('light','#f5f5f5')]:
            for wildcard in ('none','static','distinct-fx'):
                o=render.deep_merge(K.MARKS[mark],D.text_objects(shade,mode))
                o=render.deep_merge(o,{'background':{'show':True,'backgroundColor':K.solid('#000000' if mode=='dark' else '#f5f5f5')}})
                o['labelSettings'].pop('badgeColor')
                fx = '#f4f4f4' if mode == 'light' else '#111119'
                instance = None if wildcard == 'none' else {'labelSettings':{'valueColor':K.solid(shade if wildcard == 'static' else fx)}}
                rig.mount(o, 'light', instance=instance)
                g=rig.page.evaluate(K.GATHER)
                surf,alpha=D.surface_hex(g)
                fields=rig.page.evaluate("""()=>Object.fromEntries(['nvt-cat','nvt-now-value','nvt-then-value'].map(k=>[k,
                    Array.from(document.querySelectorAll('.'+k)).map(x=>[x.textContent,getComputedStyle(x).fill])]))""")
                ratios={k:min((K.ratio(K.rgba(c)[0],K.hex_rgb(surf)) for _,c in v),default=0) for k,v in fields.items()}
                expected_now = wildcard != 'distinct-fx' and not (original and wildcard == 'static')
                assert all(fields.values()), (mark,mode,wildcard,fields)
                assert ratios['nvt-cat'] >= 4.5 and ratios['nvt-then-value'] >= 4.5, (mark,mode,wildcard,ratios)
                assert (ratios['nvt-now-value'] >= 4.5) == expected_now, (mark,mode,wildcard,ratios)
                if wildcard == 'distinct-fx':
                    rgb=K.hex_rgb(fx)
                    assert all(K.rgba(c)[0] == rgb for _,c in fields['nvt-now-value']), (mark,mode,fields)
                print(mark,mode,wildcard,{k:round(v,2) for k,v in ratios.items()},flush=True)
    rig.close()
    browser.close()
