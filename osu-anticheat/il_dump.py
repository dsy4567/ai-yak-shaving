#!/usr/bin/env python3
"""用 dnfile + dncil 反汇编指定 .NET 类型的方法（无 dotnet/ILSpy 环境下的替代方案）。

用法: python il_dump.py <assembly.dll> <类型名关键字> [方法名关键字]
"""
import sys
import dnfile
from dncil.cil.body import CilMethodBody
from dncil.cil.body.reader import CilMethodBodyReaderBase


class PEReader(CilMethodBodyReaderBase):
    def __init__(self, data: bytes, pe: dnfile.dnPE):
        self.data = data
        self.pe = pe
        self.off = 0

    def read(self, n: int) -> bytes:
        b = self.data[self.off:self.off + n]
        self.off += len(b)
        return b

    def tell(self) -> int:
        return self.off

    def seek(self, rva: int) -> int:
        self.off = self.pe.get_offset_from_rva(rva)
        return self.off


def resolver(pe: dnfile.dnPE):
    md = pe.net.mdtables

    def name_of_refclass(row):
        try:
            c = row.Class
            n = getattr(c, 'row', c)
            if hasattr(n, 'Name'):
                return (getattr(n, 'TypeNamespace', None).value + '.' if getattr(n, 'TypeNamespace', None) and n.TypeNamespace.value else '') + n.Name.value
            if hasattr(n, 'TypeName'):
                return (n.TypeNamespace.value + '.' if n.TypeNamespace.value else '') + n.TypeName.value
        except Exception:
            pass
        return '?'

    def resolve(tok):
        if tok is None:
            return ''
        value = getattr(tok, 'value', tok)
        if not isinstance(value, int):
            return str(value)
        table, rid = value >> 24, value & 0xFFFFFF
        try:
            if table == 0x70:
                s = pe.net.user_strings.get(rid)
                return repr(getattr(s, 'value', str(s)))[:120]
            if table == 0x06:
                r = md.MethodDef.rows[rid - 1]
                return 'method ' + r.Name.value
            if table == 0x0A:
                r = md.MemberRef.rows[rid - 1]
                return name_of_refclass(r) + '::' + r.Name.value
            if table == 0x04:
                r = md.Field.rows[rid - 1]
                return 'field ' + r.Name.value
            if table in (0x01, 0x02):
                r = (md.TypeRef if table == 1 else md.TypeDef).rows[rid - 1]
                tn = getattr(r, 'TypeName', None) or getattr(r, 'Name', None)
                ns = getattr(r, 'TypeNamespace', None) or getattr(r, 'Namespace', None)
                return 'type ' + ((ns.value + '.') if ns and ns.value else '') + tn.value
            if table == 0x1B:
                return 'typespec 0x%08X' % value
            if table == 0x2B:
                return 'methodspec 0x%08X' % value
        except Exception as e:
            return 'tok 0x%08X (%s)' % (value, e)
        return 'tok 0x%08X' % value

    return resolve


def dump_method(pe, data, method, resolve, max_insn=400):
    print('\n--- %s (RVA 0x%X) ---' % (method.Name.value or '<unnamed>', method.Rva))
    if not method.Rva:
        print('  <no body>')
        return
    reader = PEReader(data, pe)
    reader.seek(method.Rva)
    try:
        body = CilMethodBody(reader)
    except Exception as e:
        print('  parse error:', e)
        return
    for insn in body.instructions[:max_insn]:
        operand = insn.operand
        extra = ''
        if operand is not None:
            resolved = resolve(operand)
            extra = ' ' + (resolved if resolved else repr(operand))
        print('  %04X: %-14s%s' % (insn.offset, insn.opcode.name, extra))


def main():
    path, type_kw = sys.argv[1], sys.argv[2]
    method_kw = sys.argv[3] if len(sys.argv) > 3 else None
    data = open(path, 'rb').read()
    pe = dnfile.dnPE(data=data)
    resolve = resolver(pe)
    for t in pe.net.mdtables.TypeDef.rows:
        full = (t.TypeNamespace.value + '.' if t.TypeNamespace.value else '') + t.TypeName.value
        if type_kw.lower() not in full.lower():
            continue
        print('=== TYPE %s ===' % full)
        for m in (t.MethodList or []):
            row = getattr(m, 'row', None)
            if row is None:
                continue
            if method_kw and method_kw.lower() not in (row.Name.value or '').lower():
                continue
            dump_method(pe, data, row, resolve)


if __name__ == '__main__':
    main()
