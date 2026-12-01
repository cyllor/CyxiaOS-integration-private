# Diagnostic only; no production patch. R70-F14-IRQ-RANK-COUNT-MEMORY-01
# Source: cyllor/CyxiaOS 628a30a65b4d00a45ff3a6ed9a7ee52967c989f3
# Original R68 archive SHA256: f111b6a3e5939bc5ada83b72b3bced1e5bd8cd0514a33498173f8d998576ab73
import base64,gzip,hashlib,pathlib,struct,sys
import verify_v020_irq_timing as v
sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha(pathlib.Path(v.__file__).read_bytes())=='facc947139b22b7d6fba38db0268594416670df40fb23ced38bc1d87b354d047'
CASES=[
('r68-smp-1','ba8e2a117bab8784823087cc7dfdd2f486246316c96c22a5928b6a3e33df97a3',2,1,'H4sIAAAAAAAC/+3bvUsCYRwH8EfvBQzLoxoiIazsZSg6bUiyQGhoMSgiqK05gorWoD9B6A+olrboZSiwIg5bGp1rrKEhImgQWgyf3/MEPtwlghwXfD+DXx88f889j9zwO5Wx/61N5PFpUaulUxzh485bygeHciM5xLNPHB8WaSj1DuOUL/2UK4+G63FyHLmh+ks9NF7QKDNRSqtk1M3HlPmjyvmfXFG91zvKTIlytpJ0PX9NqbsTo5zMU1YudZ6mcpwcD19T/ZjYyHvxQmmG8uKc3h8Sx4eU+dX9z79Tvedvyi19lOfTeP3+ax77X+ig3BefQ+/u3/v/JuY7E+OvdsrFbsr4puG67zoDAPV6Mj2uSwiI8lTOqVarrJylBAAAAAAAAPBBeHVtTjxrab3s8nSg1z32eyeUrdce5hk74KNPZR8sutO5rdm8X5fri3jUlfevPVkT1PdbNvp/AAAAAAAA8I3e4v5f1tv7yAV63Ylm+/+uFO/X9Qb9v/z9l/fEou9PpND/AwAAAAAAgG/MFvf/sl75aCDQ6276+//BNO/XzQb9v/z/lCdb9P12Gv0/AAAAAAAA+OYHyOgv2EBGAAA='),
('r68-nic-2','b8fc23b5c4ad301bd65b770f43e670e4b16350938235fc32880f3e1343572293',1,59,'H4sIAAAAAAAC/+2bTWgTURSFx5k6pq3WESNSlFTaBCkItXQj1NIJEXXhIlAqVVxEK4Jg/QExGoQGlUq3QURUxB8QsV240EUXonYhSsWNm24F1xIV3Wryzn2dzqNjKrShwvkWOdw3997cN4EXzpBstcD9ySmnqse/PFDx3U0Plf7aDC19wnpC8m3R1VaYXd3QUg+0fbpJaYuRp+PBOPp/60L8Shq3xaDnXzaF3k+zSvSCMf/M6IiKL12F3h6DHr44Epp/g2iv0XdiFNr6FJp4Zi+Yp+PeK+j7ohNx+TL0+Tj02CTq10q+K7pRtGDMv+c9+q3/AM1/hM5Oh+f3RFPGXCeG5P7I/PcmcKf6jDwd+zMy/yDiRzLo9zHo5yeob5b8NaLrIuZ3TqGfewY6dQ76Znjh+TuNuba0QY8+hjaf/Pv89mn07WpFnJTGe6/L53cE9TFjfs8ihLQY51mfocuGvbjL+pz/XSEvWj2it7vBev+8Cl3XvXPgQGboUMYLluz557Bj9Ne63zinr5Ub1SX/5w+lcQept5y5EkXGsg6GNuDF05UqKzuLurNv+9OvK7Pqy7GIfevv30iKu9Gn6If6EUIIIYQQQgghy2rjKx57UYb+H/u9uzO+ove9I7D/uerLPssqqags98FPpNWShycN2Z4O5df1/hoj+urn15H47fD9fgf9PyGEEEIIIYSQutGwxP5/rt/X/P/t/3NV/38j8P+ZpPLrDTX8v/79VyRZ8f3ZJP0/IYQQQgghhJC64S6x/9f9hguFFb3vbbX8f7Hq/28G/n8gpfy6W8P/6/9PRZIT359L0f8TQgghhBBCCKkbfwA6jKP7QEYAAA==')]
def strict(t,slot):
 r=struct.unpack_from('<24Q',t,slot*192); n=r[0]//2; latest=r[3]-r[2]; maximum=r[10]; count=r[7]; threshold=r[1]*25//1000000
 known=[maximum] if latest==maximum else [latest,maximum]
 return sum(x>=threshold for x in known)<=count and sum(x<threshold for x in known)<=n-count
for name,h,slot,new,encoded in CASES:
 raw=gzip.decompress(base64.b64decode(encoded));assert len(raw)==17984 and sha(raw)==h
 t,c,s=raw[:1536],raw[1536:1600],raw[1600:];v.read_rows(t,c,s);assert strict(t,slot)
 mutant=bytearray(t);struct.pack_into('<Q',mutant,slot*192+56,new);v.read_rows(mutant,c,s);assert not strict(mutant,slot)
 print(name,'original=ACCEPT mutant_legacy=ACCEPT mutant_strict=REJECT')
sys.exit(1 if '--legacy-required' in sys.argv else 0)
