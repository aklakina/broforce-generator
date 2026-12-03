#!/usr/bin/env python3
"""Minimal read-only ECMA-335 (.NET) metadata + IL reader.

Usage: ildump.py <assembly.dll> <command> [args]
  types  <regex>                 list type names matching regex
  type   <regex> [-m]            show fields/properties (and methods with -m) of matching types
  enum   <regex>                 show enum members with values
  il     <type-regex> <method-regex>   disassemble matching methods
  find   <regex>                 search all disassembled IL lines (slow-ish)
"""
import struct, sys, re, bisect

CODED = {
    'TypeDefOrRef': (2, ['TypeDef', 'TypeRef', 'TypeSpec']),
    'HasConstant': (2, ['Field', 'Param', 'Property']),
    'HasCustomAttribute': (5, ['MethodDef', 'Field', 'TypeRef', 'TypeDef', 'Param', 'InterfaceImpl', 'MemberRef',
                               'Module', 'DeclSecurity', 'Property', 'Event', 'StandAloneSig', 'ModuleRef', 'TypeSpec',
                               'Assembly', 'AssemblyRef', 'File', 'ExportedType', 'ManifestResource', 'GenericParam',
                               'GenericParamConstraint', 'MethodSpec']),
    'HasFieldMarshal': (1, ['Field', 'Param']),
    'HasDeclSecurity': (2, ['TypeDef', 'MethodDef', 'Assembly']),
    'MemberRefParent': (3, ['TypeDef', 'TypeRef', 'ModuleRef', 'MethodDef', 'TypeSpec']),
    'HasSemantics': (1, ['Event', 'Property']),
    'MethodDefOrRef': (1, ['MethodDef', 'MemberRef']),
    'MemberForwarded': (1, ['Field', 'MethodDef']),
    'Implementation': (2, ['File', 'AssemblyRef', 'ExportedType']),
    'CustomAttributeType': (3, [None, None, 'MethodDef', 'MemberRef', None]),
    'ResolutionScope': (2, ['Module', 'ModuleRef', 'AssemblyRef', 'TypeRef']),
    'TypeOrMethodDef': (1, ['TypeDef', 'MethodDef']),
}

TABLES = [
    ('Module', 'Generation:u2 Name:S Mvid:G EncId:G EncBaseId:G'),
    ('TypeRef', 'Scope:c.ResolutionScope Name:S Namespace:S'),
    ('TypeDef', 'Flags:u4 Name:S Namespace:S Extends:c.TypeDefOrRef FieldList:t.Field MethodList:t.MethodDef'),
    ('FieldPtr', 'Field:t.Field'),
    ('Field', 'Flags:u2 Name:S Sig:B'),
    ('MethodPtr', 'Method:t.MethodDef'),
    ('MethodDef', 'RVA:u4 ImplFlags:u2 Flags:u2 Name:S Sig:B ParamList:t.Param'),
    ('ParamPtr', 'Param:t.Param'),
    ('Param', 'Flags:u2 Sequence:u2 Name:S'),
    ('InterfaceImpl', 'Class:t.TypeDef Interface:c.TypeDefOrRef'),
    ('MemberRef', 'Class:c.MemberRefParent Name:S Sig:B'),
    ('Constant', 'Type:u2 Parent:c.HasConstant Value:B'),
    ('CustomAttribute', 'Parent:c.HasCustomAttribute Type:c.CustomAttributeType Value:B'),
    ('FieldMarshal', 'Parent:c.HasFieldMarshal NativeType:B'),
    ('DeclSecurity', 'Action:u2 Parent:c.HasDeclSecurity PermissionSet:B'),
    ('ClassLayout', 'PackingSize:u2 ClassSize:u4 Parent:t.TypeDef'),
    ('FieldLayout', 'Offset:u4 Field:t.Field'),
    ('StandAloneSig', 'Sig:B'),
    ('EventMap', 'Parent:t.TypeDef EventList:t.Event'),
    ('EventPtr', 'Event:t.Event'),
    ('Event', 'Flags:u2 Name:S EventType:c.TypeDefOrRef'),
    ('PropertyMap', 'Parent:t.TypeDef PropertyList:t.Property'),
    ('PropertyPtr', 'Property:t.Property'),
    ('Property', 'Flags:u2 Name:S Type:B'),
    ('MethodSemantics', 'Semantics:u2 Method:t.MethodDef Association:c.HasSemantics'),
    ('MethodImpl', 'Class:t.TypeDef Body:c.MethodDefOrRef Declaration:c.MethodDefOrRef'),
    ('ModuleRef', 'Name:S'),
    ('TypeSpec', 'Sig:B'),
    ('ImplMap', 'Flags:u2 Member:c.MemberForwarded ImportName:S ImportScope:t.ModuleRef'),
    ('FieldRVA', 'RVA:u4 Field:t.Field'),
    ('EncLog', 'Token:u4 FuncCode:u4'),
    ('EncMap', 'Token:u4'),
    ('Assembly', 'HashAlgId:u4 Major:u2 Minor:u2 Build:u2 Rev:u2 Flags:u4 PublicKey:B Name:S Culture:S'),
    ('AssemblyProcessor', 'Processor:u4'),
    ('AssemblyOS', 'PlatformId:u4 Major:u4 Minor:u4'),
    ('AssemblyRef', 'Major:u2 Minor:u2 Build:u2 Rev:u2 Flags:u4 PublicKeyOrToken:B Name:S Culture:S HashValue:B'),
    ('AssemblyRefProcessor', 'Processor:u4 AssemblyRef:t.AssemblyRef'),
    ('AssemblyRefOS', 'PlatformId:u4 Major:u4 Minor:u4 AssemblyRef:t.AssemblyRef'),
    ('File', 'Flags:u4 Name:S HashValue:B'),
    ('ExportedType', 'Flags:u4 TypeDefId:u4 Name:S Namespace:S Implementation:c.Implementation'),
    ('ManifestResource', 'Offset:u4 Flags:u4 Name:S Implementation:c.Implementation'),
    ('NestedClass', 'Nested:t.TypeDef Enclosing:t.TypeDef'),
    ('GenericParam', 'Number:u2 Flags:u2 Owner:c.TypeOrMethodDef Name:S'),
    ('MethodSpec', 'Method:c.MethodDefOrRef Instantiation:B'),
    ('GenericParamConstraint', 'Owner:t.GenericParam Constraint:c.TypeDefOrRef'),
]

PRIM = {0x01: 'void', 0x02: 'bool', 0x03: 'char', 0x04: 'sbyte', 0x05: 'byte', 0x06: 'short', 0x07: 'ushort',
        0x08: 'int', 0x09: 'uint', 0x0A: 'long', 0x0B: 'ulong', 0x0C: 'float', 0x0D: 'double', 0x0E: 'string',
        0x16: 'typedref', 0x18: 'IntPtr', 0x19: 'UIntPtr', 0x1C: 'object'}

OP1, OP2 = {}, {}


def _add(tbl, code, names, kind=''):
    for i, n in enumerate(names.split()):
        tbl[code + i] = (n, kind)


_add(OP1, 0x00, 'nop break ldarg.0 ldarg.1 ldarg.2 ldarg.3 ldloc.0 ldloc.1 ldloc.2 ldloc.3 stloc.0 stloc.1 stloc.2 stloc.3')
_add(OP1, 0x0E, 'ldarg.s ldarga.s starg.s ldloc.s ldloca.s stloc.s', 'u1')
_add(OP1, 0x14, 'ldnull ldc.i4.m1 ldc.i4.0 ldc.i4.1 ldc.i4.2 ldc.i4.3 ldc.i4.4 ldc.i4.5 ldc.i4.6 ldc.i4.7 ldc.i4.8')
_add(OP1, 0x1F, 'ldc.i4.s', 'i1')
_add(OP1, 0x20, 'ldc.i4', 'i4')
_add(OP1, 0x21, 'ldc.i8', 'i8')
_add(OP1, 0x22, 'ldc.r4', 'r4')
_add(OP1, 0x23, 'ldc.r8', 'r8')
_add(OP1, 0x25, 'dup pop')
_add(OP1, 0x27, 'jmp call calli', 'tok')
_add(OP1, 0x2A, 'ret')
_add(OP1, 0x2B, 'br.s brfalse.s brtrue.s beq.s bge.s bgt.s ble.s blt.s bne.un.s bge.un.s bgt.un.s ble.un.s blt.un.s', 'br1')
_add(OP1, 0x38, 'br brfalse brtrue beq bge bgt ble blt bne.un bge.un bgt.un ble.un blt.un', 'br4')
_add(OP1, 0x45, 'switch', 'switch')
_add(OP1, 0x46, 'ldind.i1 ldind.u1 ldind.i2 ldind.u2 ldind.i4 ldind.u4 ldind.i8 ldind.i ldind.r4 ldind.r8 ldind.ref '
                'stind.ref stind.i1 stind.i2 stind.i4 stind.i8 stind.r4 stind.r8 '
                'add sub mul div div.un rem rem.un and or xor shl shr shr.un neg not '
                'conv.i1 conv.i2 conv.i4 conv.i8 conv.r4 conv.r8 conv.u4 conv.u8')
_add(OP1, 0x6F, 'callvirt cpobj ldobj', 'tok')
_add(OP1, 0x72, 'ldstr', 'tok')
_add(OP1, 0x73, 'newobj castclass isinst', 'tok')
_add(OP1, 0x76, 'conv.r.un')
_add(OP1, 0x79, 'unbox', 'tok')
_add(OP1, 0x7A, 'throw')
_add(OP1, 0x7B, 'ldfld ldflda stfld ldsfld ldsflda stsfld stobj', 'tok')
_add(OP1, 0x82, 'conv.ovf.i1.un conv.ovf.i2.un conv.ovf.i4.un conv.ovf.i8.un conv.ovf.u1.un conv.ovf.u2.un '
                'conv.ovf.u4.un conv.ovf.u8.un conv.ovf.i.un conv.ovf.u.un')
_add(OP1, 0x8C, 'box newarr', 'tok')
_add(OP1, 0x8E, 'ldlen')
_add(OP1, 0x8F, 'ldelema', 'tok')
_add(OP1, 0x90, 'ldelem.i1 ldelem.u1 ldelem.i2 ldelem.u2 ldelem.i4 ldelem.u4 ldelem.i8 ldelem.i ldelem.r4 ldelem.r8 '
                'ldelem.ref stelem.i stelem.i1 stelem.i2 stelem.i4 stelem.i8 stelem.r4 stelem.r8 stelem.ref')
_add(OP1, 0xA3, 'ldelem stelem unbox.any', 'tok')
_add(OP1, 0xB3, 'conv.ovf.i1 conv.ovf.u1 conv.ovf.i2 conv.ovf.u2 conv.ovf.i4 conv.ovf.u4 conv.ovf.i8 conv.ovf.u8')
_add(OP1, 0xC2, 'refanyval', 'tok')
_add(OP1, 0xC3, 'ckfinite')
_add(OP1, 0xC6, 'mkrefany', 'tok')
_add(OP1, 0xD0, 'ldtoken', 'tok')
_add(OP1, 0xD1, 'conv.u2 conv.u1 conv.i conv.ovf.i conv.ovf.u add.ovf add.ovf.un mul.ovf mul.ovf.un sub.ovf sub.ovf.un endfinally')
_add(OP1, 0xDD, 'leave', 'br4')
_add(OP1, 0xDE, 'leave.s', 'br1')
_add(OP1, 0xDF, 'stind.i conv.u')
_add(OP2, 0x00, 'arglist ceq cgt cgt.un clt clt.un')
_add(OP2, 0x06, 'ldftn ldvirtftn', 'tok')
_add(OP2, 0x09, 'ldarg ldarga starg ldloc ldloca stloc', 'u2')
_add(OP2, 0x0F, 'localloc')
_add(OP2, 0x11, 'endfilter')
_add(OP2, 0x12, 'unaligned.', 'u1')
_add(OP2, 0x13, 'volatile. tail.')
_add(OP2, 0x15, 'initobj constrained.', 'tok')
_add(OP2, 0x17, 'cpblk initblk')
_add(OP2, 0x19, 'no.', 'u1')
_add(OP2, 0x1A, 'rethrow')
_add(OP2, 0x1C, 'sizeof', 'tok')
_add(OP2, 0x1D, 'refanytype readonly.')


class Table:
    pass


class Meta:
    def __init__(self, path):
        self.d = d = open(path, 'rb').read()
        pe = struct.unpack_from('<I', d, 0x3C)[0]
        assert d[pe:pe + 4] == b'PE\0\0', 'not a PE file'
        nsec = struct.unpack_from('<H', d, pe + 6)[0]
        optsz = struct.unpack_from('<H', d, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from('<H', d, opt)[0]
        dd = opt + (96 if magic == 0x10b else 112)
        self.secs = []
        so = opt + optsz
        for i in range(nsec):
            vs, va, rs, rp = struct.unpack_from('<IIII', d, so + 40 * i + 8)
            self.secs.append((va, max(vs, rs), rp))
        cli_rva = struct.unpack_from('<I', d, dd + 14 * 8)[0]
        cli = self.off(cli_rva)
        md = self.off(struct.unpack_from('<I', d, cli + 8)[0])
        assert struct.unpack_from('<I', d, md)[0] == 0x424A5342, 'bad metadata signature'
        verlen = struct.unpack_from('<I', d, md + 12)[0]
        p = md + 16 + verlen
        nstreams = struct.unpack_from('<H', d, p + 2)[0]
        p += 4
        self.streams = {}
        for _ in range(nstreams):
            o, s = struct.unpack_from('<II', d, p)
            p += 8
            e = d.index(b'\0', p)
            name = d[p:e].decode('ascii')
            p = (e + 4) & ~3
            self.streams[name] = (md + o, s)
        self.str_off = self.streams['#Strings'][0]
        self.blob_off = self.streams['#Blob'][0]
        self.us_off = self.streams.get('#US', (0, 0))[0]
        ts = self.streams.get('#~') or self.streams['#-']
        t0 = ts[0]
        heaps = d[t0 + 6]
        valid = struct.unpack_from('<Q', d, t0 + 8)[0]
        p = t0 + 24
        rows = [0] * 64
        for i in range(64):
            if valid >> i & 1:
                rows[i] = struct.unpack_from('<I', d, p)[0]
                p += 4
        names = [t[0] for t in TABLES]
        rowcount = {n: rows[i] for i, n in enumerate(names)}
        ssz = 4 if heaps & 1 else 2
        gsz = 4 if heaps & 2 else 2
        bsz = 4 if heaps & 4 else 2
        self.t = {}
        for i, (name, spec) in enumerate(TABLES):
            t = Table()
            t.name, t.rows, t.cols, t.ix = name, rows[i], [], {}
            o = 0
            for c in spec.split():
                cn, kind = c.split(':')
                if kind in ('u1', 'u2', 'u4'):
                    sz = int(kind[1])
                elif kind == 'S':
                    sz = ssz
                elif kind == 'G':
                    sz = gsz
                elif kind == 'B':
                    sz = bsz
                elif kind.startswith('t.'):
                    sz = 4 if rowcount[kind[2:]] >= 0x10000 else 2
                else:
                    bits, tabs = CODED[kind[2:]]
                    mx = max(rowcount[x] for x in tabs if x)
                    sz = 4 if mx >= (1 << (16 - bits)) else 2
                t.ix[cn] = len(t.cols)
                t.cols.append((cn, o, sz, kind))
                o += sz
            t.rowsize = o
            t.off = p
            p += o * t.rows
            self.t[name] = t
        self.enclosing = {}
        for i in range(1, self.t['NestedClass'].rows + 1):
            n, e = self.row('NestedClass', i)
            self.enclosing[n] = e
        td = self.t['TypeDef']
        self.field_starts = [self.get('TypeDef', i, 'FieldList') for i in range(1, td.rows + 1)]
        self.method_starts = [self.get('TypeDef', i, 'MethodList') for i in range(1, td.rows + 1)]
        self._tdname = {}
        self._const = None
        self._attrs = None

    # ---- raw access -------------------------------------------------
    def off(self, rva):
        for va, sz, rp in self.secs:
            if va <= rva < va + sz:
                return rva - va + rp
        raise ValueError('rva %x not mapped' % rva)

    def row(self, tname, i):
        t = self.t[tname]
        base = t.off + (i - 1) * t.rowsize
        d = self.d
        return [int.from_bytes(d[base + o:base + o + s], 'little') for (_, o, s, _) in t.cols]

    def get(self, tname, i, col):
        t = self.t[tname]
        _, o, s, _ = t.cols[t.ix[col]]
        base = t.off + (i - 1) * t.rowsize + o
        return int.from_bytes(self.d[base:base + s], 'little')

    def s(self, o):
        a = self.str_off + o
        return self.d[a:self.d.index(b'\0', a)].decode('utf-8', 'replace')

    def _clen(self, a):
        d = self.d
        x = d[a]
        if x < 0x80:
            return x, a + 1
        if x & 0xC0 == 0x80:
            return ((x & 0x3F) << 8) | d[a + 1], a + 2
        return ((x & 0x1F) << 24) | (d[a + 1] << 16) | (d[a + 2] << 8) | d[a + 3], a + 4

    def blob(self, o):
        n, a = self._clen(self.blob_off + o)
        return self.d[a:a + n]

    def us(self, o):
        n, a = self._clen(self.us_off + o)
        return self.d[a:a + n - 1].decode('utf-16le', 'replace') if n else ''

    def coded(self, kind, v):
        bits, tabs = CODED[kind]
        return tabs[v & ((1 << bits) - 1)], v >> bits

    # ---- names ------------------------------------------------------
    def typedef_name(self, i):
        r = self._tdname.get(i)
        if r is None:
            n = self.s(self.get('TypeDef', i, 'Name'))
            if i in self.enclosing:
                r = self.typedef_name(self.enclosing[i]) + '/' + n
            else:
                ns = self.s(self.get('TypeDef', i, 'Namespace'))
                r = (ns + '.' if ns else '') + n
            self._tdname[i] = r
        return r

    def typeref_name(self, i):
        scope, n, ns = self.row('TypeRef', i)
        tab, r = self.coded('ResolutionScope', scope)
        n = self.s(n)
        if tab == 'TypeRef' and r:
            return self.typeref_name(r) + '/' + n
        ns = self.s(ns)
        return (ns + '.' if ns else '') + n

    def tdor(self, tab, r):
        if r == 0:
            return '<none>'
        if tab == 'TypeDef':
            return self.typedef_name(r)
        if tab == 'TypeRef':
            return self.typeref_name(r)
        if tab == 'TypeSpec':
            return Sig(self, self.blob(self.get('TypeSpec', r, 'Sig'))).type()
        return '%s#%d' % (tab, r)

    def field_owner(self, f):
        return bisect.bisect_right(self.field_starts, f)

    def method_owner(self, m):
        return bisect.bisect_right(self.method_starts, m)

    def field_type(self, f):
        return Sig(self, self.blob(self.get('Field', f, 'Sig'))).field()

    def field_str(self, f):
        return '%s %s::%s' % (self.field_type(f), self.typedef_name(self.field_owner(f)),
                              self.s(self.get('Field', f, 'Name')))

    def method_sig(self, m):
        return Sig(self, self.blob(self.get('MethodDef', m, 'Sig'))).method()

    def method_str(self, m):
        ret, ps = self.method_sig(m)
        return '%s %s::%s(%s)' % (ret, self.typedef_name(self.method_owner(m)),
                                  self.s(self.get('MethodDef', m, 'Name')), ', '.join(ps))

    def memberref_str(self, r):
        cls, n, sig = self.row('MemberRef', r)
        tab, cr = self.coded('MemberRefParent', cls)
        owner = self.method_str(cr) if tab == 'MethodDef' else self.tdor(tab, cr)
        b = self.blob(sig)
        if b and b[0] == 0x06:
            return '%s %s::%s' % (Sig(self, b).field(), owner, self.s(n))
        ret, ps = Sig(self, b).method()
        return '%s %s::%s(%s)' % (ret, owner, self.s(n), ', '.join(ps))

    def tokstr(self, tok):
        t, r = tok >> 24, tok & 0xFFFFFF
        try:
            if t == 0x70:
                return repr(self.us(r))
            if t == 0x01:
                return self.typeref_name(r)
            if t == 0x02:
                return self.typedef_name(r)
            if t == 0x1B:
                return self.tdor('TypeSpec', r)
            if t == 0x04:
                return self.field_str(r)
            if t == 0x06:
                return self.method_str(r)
            if t == 0x0A:
                return self.memberref_str(r)
            if t == 0x2B:
                m, inst = self.row('MethodSpec', r)
                tab, mr = self.coded('MethodDefOrRef', m)
                base = self.method_str(mr) if tab == 'MethodDef' else self.memberref_str(mr)
                sg = Sig(self, self.blob(inst))
                sg.p = 1
                n = sg.u()
                return base + '<' + ', '.join(sg.type() for _ in range(n)) + '>'
        except Exception as e:  # keep disassembly going on odd tokens
            return 'tok:%08x (%s)' % (tok, e)
        return 'tok:%08x' % tok

    # ---- constants / attributes ------------------------------------
    def constants(self):
        if self._const is None:
            self._const = {}
            fmts = {0x02: '<?', 0x04: '<b', 0x05: '<B', 0x06: '<h', 0x07: '<H', 0x08: '<i', 0x09: '<I',
                    0x0A: '<q', 0x0B: '<Q', 0x0C: '<f', 0x0D: '<d'}
            for i in range(1, self.t['Constant'].rows + 1):
                ty, parent, val = self.row('Constant', i)
                tab, r = self.coded('HasConstant', parent)
                if tab != 'Field':
                    continue
                b = self.blob(val)
                ty &= 0xFF
                fmt = fmts.get(ty)
                if fmt:
                    v = struct.unpack(fmt, b)[0]
                elif ty == 0x0E:
                    v = b.decode('utf-16le', 'replace')
                elif ty == 0x03:
                    v = chr(struct.unpack('<H', b)[0])
                else:
                    v = None
                self._const[r] = v
        return self._const

    def attrs(self):
        if self._attrs is None:
            self._attrs = {}
            for i in range(1, self.t['CustomAttribute'].rows + 1):
                parent, ty, val = self.row('CustomAttribute', i)
                ptab, pr = self.coded('HasCustomAttribute', parent)
                ttab, tr = self.coded('CustomAttributeType', ty)
                if ttab == 'MethodDef':
                    an = self.typedef_name(self.method_owner(tr))
                elif ttab == 'MemberRef':
                    tab, cr = self.coded('MemberRefParent', self.get('MemberRef', tr, 'Class'))
                    an = self.tdor(tab, cr)
                else:
                    an = '?'
                an = an.split('.')[-1]
                if an.endswith('Attribute'):
                    an = an[:-9]
                b = self.blob(val)
                arg = ''
                if len(b) > 4 and b[:2] == b'\x01\x00' and b[2] != 0xFF:
                    n = b[2]
                    cand = b[3:3 + n]
                    if n and len(cand) == n and all(32 <= c < 127 for c in cand):
                        arg = '("%s")' % cand.decode('ascii')
                self._attrs.setdefault((ptab, pr), []).append(an + arg)
        return self._attrs

    # ---- IL ---------------------------------------------------------
    def body(self, m):
        rva = self.get('MethodDef', m, 'RVA')
        if not rva:
            return None
        o = self.off(rva)
        b = self.d[o]
        if b & 3 == 2:
            return self.d[o + 1:o + 1 + (b >> 2)]
        flags, maxstack, size, loc = struct.unpack_from('<HHII', self.d, o)
        hs = (flags >> 12) * 4
        return self.d[o + hs:o + hs + size]

    def disasm(self, m):
        code = self.body(m)
        if code is None:
            return
        p, n = 0, len(code)
        while p < n:
            start = p
            op = code[p]
            p += 1
            if op == 0xFE:
                name, kind = OP2.get(code[p], ('fe%02x' % code[p], ''))
                p += 1
            else:
                name, kind = OP1.get(op, ('op%02x' % op, ''))
            arg = ''
            if kind == 'u1':
                arg = str(code[p])
                p += 1
            elif kind == 'i1':
                arg = str(struct.unpack_from('<b', code, p)[0])
                p += 1
            elif kind == 'u2':
                arg = str(struct.unpack_from('<H', code, p)[0])
                p += 2
            elif kind == 'i4':
                arg = str(struct.unpack_from('<i', code, p)[0])
                p += 4
            elif kind == 'i8':
                arg = str(struct.unpack_from('<q', code, p)[0])
                p += 8
            elif kind == 'r4':
                arg = repr(struct.unpack_from('<f', code, p)[0])
                p += 4
            elif kind == 'r8':
                arg = repr(struct.unpack_from('<d', code, p)[0])
                p += 8
            elif kind == 'br1':
                arg = 'IL_%04x' % (p + 1 + struct.unpack_from('<b', code, p)[0])
                p += 1
            elif kind == 'br4':
                arg = 'IL_%04x' % (p + 4 + struct.unpack_from('<i', code, p)[0])
                p += 4
            elif kind == 'tok':
                arg = self.tokstr(struct.unpack_from('<I', code, p)[0])
                p += 4
            elif kind == 'switch':
                cnt = struct.unpack_from('<I', code, p)[0]
                p += 4
                base = p + 4 * cnt
                arg = '(' + ', '.join('IL_%04x' % (base + struct.unpack_from('<i', code, p + 4 * k)[0])
                                      for k in range(cnt)) + ')'
                p = base
            yield start, name, arg

    # ---- type helpers ----------------------------------------------
    def _range(self, i, starts, total):
        a = starts[i - 1]
        b = starts[i] if i < len(starts) else total + 1
        return range(a, b)

    def fields_of(self, i):
        return self._range(i, self.field_starts, self.t['Field'].rows)

    def methods_of(self, i):
        return self._range(i, self.method_starts, self.t['MethodDef'].rows)

    def base_of(self, i):
        tab, r = self.coded('TypeDefOrRef', self.get('TypeDef', i, 'Extends'))
        return self.tdor(tab, r) if r else None

    def find_types(self, rx):
        rx = re.compile(rx)
        for i in range(1, self.t['TypeDef'].rows + 1):
            if rx.search(self.typedef_name(i)):
                yield i


class Sig:
    def __init__(self, m, b):
        self.m, self.b, self.p = m, b, 0

    def u(self):
        b = self.b
        x = b[self.p]
        if x < 0x80:
            self.p += 1
            return x
        if x & 0xC0 == 0x80:
            v = ((x & 0x3F) << 8) | b[self.p + 1]
            self.p += 2
            return v
        v = ((x & 0x1F) << 24) | (b[self.p + 1] << 16) | (b[self.p + 2] << 8) | b[self.p + 3]
        self.p += 4
        return v

    def tok(self):
        v = self.u()
        return self.m.tdor(['TypeDef', 'TypeRef', 'TypeSpec', 'TypeDef'][v & 3], v >> 2)

    def type(self):
        e = self.b[self.p]
        self.p += 1
        if e in PRIM:
            return PRIM[e]
        if e in (0x11, 0x12):
            return self.tok()
        if e == 0x0F:
            return self.type() + '*'
        if e == 0x10:
            return self.type() + '&'
        if e == 0x13:
            return '!%d' % self.u()
        if e == 0x1E:
            return '!!%d' % self.u()
        if e == 0x1D:
            return self.type() + '[]'
        if e == 0x14:
            t = self.type()
            rank = self.u()
            for _ in range(self.u()):
                self.u()
            for _ in range(self.u()):
                self.u()
            return t + '[' + ',' * (rank - 1) + ']'
        if e == 0x15:
            self.p += 1
            t = self.tok()
            n = self.u()
            return t + '<' + ', '.join(self.type() for _ in range(n)) + '>'
        if e in (0x1F, 0x20):
            self.tok()
            return self.type()
        if e in (0x45, 0x41):
            return self.type()
        if e == 0x1B:
            ret, ps = self.method()
            return 'fnptr %s(%s)' % (ret, ', '.join(ps))
        return '?%02x' % e

    def method(self):
        cc = self.b[self.p]
        self.p += 1
        if cc & 0x10:
            self.u()
        n = self.u()
        ret = self.type()
        return ret, [self.type() for _ in range(n)]

    def field(self):
        self.p += 1
        return self.type()


ACCESS = {1: 'private', 2: 'privprot', 3: 'internal', 4: 'protected', 5: 'protint', 6: 'public'}


def show_type(m, i, with_methods):
    flags = m.get('TypeDef', i, 'Flags')
    tags = []
    if flags & 0x2000:
        tags.append('serializable')
    if flags & 0x80:
        tags.append('abstract')
    if flags & 0x20:
        tags.append('interface')
    ta = m.attrs().get(('TypeDef', i), [])
    print('=== %s : %s  [%s] %s' % (m.typedef_name(i), m.base_of(i), ' '.join(tags), ' '.join('[' + a + ']' for a in ta)))
    consts = m.constants()
    for f in m.fields_of(i):
        fl = m.get('Field', f, 'Flags')
        mods = [ACCESS.get(fl & 7, '?')]
        if fl & 0x10:
            mods.append('static')
        if fl & 0x40:
            mods.append('const')
        if fl & 0x80:
            mods.append('NONSERIALIZED')
        at = m.attrs().get(('Field', f), [])
        c = consts.get(f)
        print('  F %-16s %s %s%s %s' % (' '.join(mods), m.field_type(f), m.s(m.get('Field', f, 'Name')),
                                         '' if c is None else ' = %r' % (c,), ' '.join('[' + a + ']' for a in at)))
    pm = m.t['PropertyMap']
    for k in range(1, pm.rows + 1):
        parent, plist = m.row('PropertyMap', k)
        if parent == i:
            end = m.get('PropertyMap', k + 1, 'PropertyList') if k < pm.rows else m.t['Property'].rows + 1
            for p in range(plist, end):
                fl, n, ty = m.row('Property', p)
                sg = Sig(m, m.blob(ty))
                sg.p = 1
                sg.u()
                at = m.attrs().get(('Property', p), [])
                print('  P %s %s %s' % (sg.type(), m.s(n), ' '.join('[' + a + ']' for a in at)))
    if with_methods:
        for md in m.methods_of(i):
            ret, ps = m.method_sig(md)
            fl = m.get('MethodDef', md, 'Flags')
            print('  M %-9s%s %s %s(%s)' % (ACCESS.get(fl & 7, '?'), ' static' if fl & 0x10 else '', ret,
                                            m.s(m.get('MethodDef', md, 'Name')), ', '.join(ps)))


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return
    path, cmd, args = sys.argv[1], sys.argv[2], sys.argv[3:]
    m = Meta(path)
    if cmd == 'types':
        for i in m.find_types(args[0]):
            fl = m.get('TypeDef', i, 'Flags')
            print('%s : %s%s' % (m.typedef_name(i), m.base_of(i), '  [serializable]' if fl & 0x2000 else ''))
    elif cmd == 'type':
        for i in m.find_types(args[0]):
            show_type(m, i, '-m' in args)
    elif cmd == 'enum':
        consts = m.constants()
        for i in m.find_types(args[0]):
            if m.base_of(i) != 'System.Enum':
                continue
            vals = [(consts.get(f), m.s(m.get('Field', f, 'Name'))) for f in m.fields_of(i)
                    if m.get('Field', f, 'Flags') & 0x40]
            print('=== enum %s (%d)' % (m.typedef_name(i), len(vals)))
            print('  ' + ', '.join('%s=%s' % (n, v) for v, n in vals))
    elif cmd == 'il':
        mrx = re.compile(args[1])
        for i in m.find_types(args[0]):
            for md in m.methods_of(i):
                if mrx.search(m.s(m.get('MethodDef', md, 'Name'))):
                    print('--- ' + m.method_str(md))
                    for o, n, a in m.disasm(md):
                        print('  IL_%04x  %-12s %s' % (o, n, a))
    elif cmd == 'find':
        rx = re.compile(args[0])
        for md in range(1, m.t['MethodDef'].rows + 1):
            hits = []
            try:
                for o, n, a in m.disasm(md):
                    line = '%s %s' % (n, a)
                    if rx.search(line):
                        hits.append('  IL_%04x  %s' % (o, line))
            except Exception as e:
                hits.append('  <disasm error: %s>' % e)
            if hits:
                print('--- ' + m.method_str(md))
                print('\n'.join(hits[:12]))
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
