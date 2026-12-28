def bdec(s, i=0):
    c = s[i:i + 1]
    if c == b"i":
        j = s.index(b"e", i)
        return int(s[i + 1:j]), j + 1
    if c in (b"l", b"d"):
        i += 1
        out = [] if c == b"l" else {}
        while s[i:i + 1] != b"e":
            if c == b"l":
                v, i = bdec(s, i)
                out.append(v)
            else:
                k, i = bdec(s, i)
                v, i = bdec(s, i)
                if k not in PULAR:
                    out[k] = v
        return out, i + 1
    j = s.index(b":", i)
    n = int(s[i:j])
    return s[j + 1:j + 1 + n], j + 1 + n
PULAR=set()
