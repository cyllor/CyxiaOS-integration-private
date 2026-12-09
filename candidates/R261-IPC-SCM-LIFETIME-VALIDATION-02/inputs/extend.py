from pathlib import Path
p=Path('red/tools/test_os_signal_restart.py')
s=p.read_text()
a="""                self.append(b'ELF pid=7 started;\\n' + start + prefix + b' SELF_CYCLE PASS\\n'
                            + prefix + b' PASS\\n' + terminal_record + b'\\n')"""
b="""                launch = b'ELF pid=7 started;\\n'
                stages = start + prefix + b' SELF_CYCLE PASS\\n' + prefix + b' PASS\\n'
                terminal = terminal_record + b'\\n'
                payload = launch + stages + terminal
                if scenario == 'stages_before_launch': payload = stages + launch + terminal
                if scenario == 'stages_after_exit': payload = launch + terminal + stages
                if scenario == 'duplicate_launch': payload = launch + launch + stages + terminal
                if scenario == 'prefixed_stage': payload = launch + stages + b'junk ' + prefix + b' PASS\\n' + terminal
                if scenario == 'other_pid_lifetime': payload = launch + b'ELF pid=8 started;\\nUSER pid=8 Exited code=0\\n' + stages + terminal
                self.append(payload)"""
assert a in s;s=s.replace(a,b)
a="                    if scenario == 'post_quit_duplicate_terminal': self.append(terminal_record + b'\\n')"
assert a in s;s=s.replace(a,a+"\n                    if scenario == 'post_quit_duplicate_launch': self.append(b'ELF pid=7 started;\\n')")
a='    def test_timeout_invalid(self):'
b='''    def test_strict_probe_process_lifetime(self):
        for marker in ('SCM_PROBE', 'SOCKET_RIGHTS_PROBE'):
            for scenario, expected in (('clean', 0), ('other_pid_lifetime', 0),
                    ('stages_before_launch', 1), ('stages_after_exit', 1),
                    ('duplicate_launch', 1), ('prefixed_stage', 1),
                    ('post_quit_duplicate_launch', 1)):
                with self.subTest(marker=marker, scenario=scenario):
                    rc, result, raw, actual = self.exercise(scenario, marker=marker)
                    print(marker, scenario, 'rc=', rc, 'status=', result['status'],
                          'eof=', result.get('serial_eof'), 'qemu_exit=', actual,
                          'error=', result.get('error'), 'terminal_errors=', result.get('terminal_errors'),
                          'raw=', repr(raw))
                    self.assertEqual((rc,result['status']), (expected,'PASS' if expected == 0 else 'FAIL'))
                    self.assertEqual(result['serial_sha256'], hashlib.sha256(raw).hexdigest())
                    self.assertTrue(result['serial_eof'])
                    self.assertEqual(actual, 0)

'''
assert a in s;s=s.replace(a,b+a);p.write_text(s);Path('green/tools/test_os_signal_restart.py').write_text(s)
p=Path('green/tools/os_signal_restart.py');s=p.read_text();a='''    def validate_scm_stages(raw, checks):
        expected = [('SCM_PROBE ' + name + ' PASS').encode() for name in checks]
        expected.append(b'SCM_PROBE PASS')
        rows = [line for line in bytes(raw).splitlines() if line.startswith(b'SCM_PROBE ')]
        pc.require(rows == expected, 'SCM stage identity, order or multiplicity mismatch')''';b='''    def validate_scm_stages(raw, checks, pid):
        lines = bytes(raw).splitlines()
        expected = [('SCM_PROBE ' + name + ' PASS').encode() for name in checks]
        expected.append(b'SCM_PROBE PASS')
        positions = [i for i, line in enumerate(lines) if b'SCM_PROBE ' in line]
        pc.require([lines[i] for i in positions] == expected,
                   'SCM stage identity, order or multiplicity mismatch')
        starts = [i for i, line in enumerate(lines) if re.match(rb'ELF pid=' + pid + rb' started;', line)]
        exits = [i for i, line in enumerate(lines) if re.match(rb'USER pid=' + pid + rb' Exited code=', line)]
        pc.require(len(starts) == len(exits) == 1 and
                   starts[0] < positions[0] <= positions[-1] < exits[0],
                   'SCM stage outside the matched process lifetime')''';assert a in s;s=s.replace(a,b);assert s.count('validate_scm_stages(console.raw[at:], checks)')==2;s=s.replace('validate_scm_stages(console.raw[at:], checks)','validate_scm_stages(console.raw[at:], checks, pid)');p.write_text(s)
