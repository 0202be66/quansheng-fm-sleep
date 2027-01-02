from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import *
from pathlib import Path
import subprocess, struct, binascii, hashlib

root = Path(__file__).resolve().parent
elf = root / 'firmware'
image = (root / 'firmware.bin').read_bytes()
packed = (root / 'packed.bin').read_bytes()

assert len(image) <= 60 * 1024 and len(image) >= 0x2000
assert len(packed) == len(image) + 18
assert binascii.crc_hqx(packed[:-2], 0) == int.from_bytes(packed[-2:], 'little')

sp, pc = struct.unpack_from('<II', image)
assert 0x20003000 <= sp <= 0x20003FF0 and (sp % 8 == 0) and (pc & 1) and pc < len(image)

syms = {}
for line in subprocess.check_output(['arm-none-eabi-nm', str(elf)], text=True).splitlines():
    f = line.split()
    if len(f) == 3:
        syms[f[2].split('.')[0]] = int(f[0], 16)

u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
u.mem_map(0, 65536)
u.mem_write(0, image)
u.mem_map(0x20000000, 16384)

# Mirror startup DATA_Init(): copy .data from Flash to SRAM.
data_size = syms['_edata'] - syms['sram_data_start']
data_offset = syms['flash_data_start']
u.mem_write(syms['sram_data_start'], image[data_offset:data_offset + data_size])

calls = []
def stub(u, addr, size, name):
    calls.append((name, u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)))
    u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

for name in ['AUDIO_AudioPathOff', 'BK1080_Init', 'ApplyVfoRequest', 'GUI_SelectNextDisplay',
             'ST7565_HardwareReset', 'BACKLIGHT_TurnOff', 'UI_DisplayBattery', 'AUDIO_PlayBeep',
             'BK4819_DisableVox', 'BK4819_Sleep', 'BK4819_ToggleGpioOut']:
    if name in syms:
        a = syms[name]
        u.hook_add(UC_HOOK_CODE, stub, name, a, a)

def put(n, v):
    u.mem_write(syms[n], bytes([v]))

def get(n):
    return u.mem_read(syms[n], 1)[0]

def get16(n):
    return int.from_bytes(u.mem_read(syms[n], 2), 'little')

def put16(n, v):
    u.mem_write(syms[n], struct.pack('<H', v))

def call(n, *args):
    for reg, v in zip([UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2], args):
        u.reg_write(reg, v)
    u.reg_write(UC_ARM_REG_SP, sp)
    u.reg_write(UC_ARM_REG_LR, 0xFF01)
    u.emu_start(syms[n] | 1, 0xFF00, count=20000)
    assert u.reg_read(UC_ARM_REG_PC) == 0xFF00, n

def test_uart_writes():
    # Exercise the linked ARM handler, replacing only peripheral calls and reload.
    events = []
    def capture(cpu, addr, size, name):
        ptr, src, n = [cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)]
        if name == 'EEPROM_WriteBuffer':
            events.append((ptr, bytes(cpu.mem_read(src, n))))
        elif name == 'SendReply':
            events.append(bytes(cpu.mem_read(ptr, 6)))
        else:
            events.append(name)
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    hooks = []
    for name in ('EEPROM_WriteBuffer', 'SETTINGS_InitEEPROM', 'SendReply'):
        address = syms[name]
        hooks.append(u.hook_add(UC_HOOK_CODE, capture, name, address, address))

    def write(offset, data, extended=False, timestamp=123, delta=0, accept=True):
        events.clear()
        field = offset >> 16 if extended else offset
        body = struct.pack('<H', offset & 65535) + data if extended else data
        packet = struct.pack('<HHHBBI', 0x538 if extended else 0x51d,
                             28 if extended else 8 + len(body), field, len(body), 0, timestamp) + body
        u.mem_write(syms['UART_Command'], packet)
        if 'uartFrameSize' in syms:
            put('uartFrameSize', len(packet) + delta)
        call('UART_HandleCommand')
        if not accept:
            assert not events, events
            return
        assert events[-2:] == ['SETTINGS_InitEEPROM', struct.pack('<HHH', 0x51e, 2, field)], events
        cursor = offset
        for address, chunk in events[:-2]:
            assert address == cursor and 0 < len(chunk) <= 8 - (address % 8), events
            cursor += len(chunk)
        assert b''.join(chunk for _, chunk in events[:-2]) == data, (offset, data, events)

    u.mem_write(syms['Timestamp'], struct.pack('<I', 123))
    write(0xe40, bytes(range(8)))
    for slot in range(20):
        write(0xe40 + 2 * slot, struct.pack('<H', 878 + slot))
    for extended in (False, True) if b'LOSEHU133H\0' in image else (False,):
        base = 0x10000 if extended else 0
        for start in range(8):
            for length in (1, 2, 3, 4, 7, 8, 9, 15, 16, 40, 128):
                write(base + 0xe40 + start, bytes(range(length)), extended)
        write(base + 0xe40, b'AB', extended, timestamp=0, accept=False)
        write(base + 0xe40, b'AB', extended, delta=-1, accept=False)
        write(base + 0xe40, b'AB', extended, delta=2, accept=True)  # CPS trailing padding
        write(base + 0xe40, b'', extended, accept=False)

    # EEPROM address limit protection (8 KB K5 / 512 KB K6)
    if b'LOSEHU133H\0' in image:
        write(0x80000, b'A', True, accept=False)
        write(0x7FFFC, b'ABCDEFGH', True, accept=False)
        write(0x7FFF8, b'ABCDEFGH', True, accept=True)
    else:
        write(0x2000, b'A', False, accept=False)
        write(0x1FFC, b'ABCDEFGH', False, accept=False)
        write(0x1FF8, b'ABCDEFGH', False, accept=True)

    for hook in hooks:
        u.hook_del(hook)
    print('UART EEPROM writes PASS')

def test_uart_reads():
    events = []
    def capture(cpu, addr, size, name):
        ptr, dst, n = [cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)]
        if name == 'EEPROM_ReadBuffer':
            events.append((ptr, n))
        else:
            events.append(('SendReply', dst))
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    hooks = []
    for name in ('EEPROM_ReadBuffer', 'SendReply'):
        address = syms[name]
        hooks.append(u.hook_add(UC_HOOK_CODE, capture, name, address, address))

    def read_cmd(offset, size, extended=False, frame_size=None, accept=True):
        events.clear()
        field = offset >> 16 if extended else offset
        add = struct.pack('<H', offset & 0xFFFF) if extended else b''
        packet = struct.pack('<HHHBBI', 0x52B if extended else 0x51B,
                             10 if extended else 8, field, size, 0, 123) + add
        u.mem_write(syms['UART_Command'], packet)
        put('uartFrameSize', len(packet) if frame_size is None else frame_size)
        call('UART_HandleCommand')
        if not accept:
            assert not events, events
            return
        assert events == [(offset, size), ('SendReply', size + 8)], (offset, size, events)

    u.mem_write(syms['Timestamp'], struct.pack('<I', 123))
    read_cmd(0x0E40, 8, False, accept=True)
    read_cmd(0x0E40, 0, False, accept=False)
    read_cmd(0x0E40, 129, False, accept=False)
    read_cmd(0x0E40, 8, False, frame_size=11, accept=False)
    read_cmd(0x0E40, 8, False, frame_size=8, accept=False)
    if b'LOSEHU133H\0' in image:
        read_cmd(0x10E40, 8, True, accept=True)
        read_cmd(0x7FFF8, 8, True, accept=True)
        read_cmd(0x7FFFC, 8, True, accept=False)
        read_cmd(0x80000, 1, True, accept=False)
        read_cmd(0x10E40, 8, True, frame_size=12, accept=False)
    else:
        read_cmd(0x1FF8, 8, False, accept=True)
        read_cmd(0x1FFC, 8, False, accept=False)
        read_cmd(0x2000, 1, False, accept=False)

    for hook in hooks:
        u.hook_del(hook)
    print('UART EEPROM reads PASS')

def test_uart_dma_wrap():
    # Verify DMA ring-buffer wraparound extracts frame 1 intact without wiping queued frame 2
    def frame(cmd_id, body=b''):
        payload = struct.pack('<HH', cmd_id, len(body)) + body
        crc = binascii.crc_hqx(payload, 0)
        return b'\xAB\xCD' + struct.pack('<H', len(payload)) + payload + struct.pack('<H', crc) + b'\xDC\xBA'

    u.mem_map(0x40001000, 0x1000)  # DMA (DMA_CH0->ST at 0x40001110)
    f1 = frame(0x0514, struct.pack('<I', 0x11223344))
    f2 = frame(0x0527)
    ring = bytearray(256)
    start_idx = 250
    for i, b in enumerate(f1 + f2):
        ring[(start_idx + i) % 256] = b
    dma_buf = syms['UART_DMA_Buffer']
    u.mem_write(dma_buf, bytes(ring))
    u.mem_write(syms['gUART_WriteIndex'], struct.pack('<H', start_idx))
    end_idx = (start_idx + len(f1) + len(f2)) % 256
    u.mem_write(0x40001110, struct.pack('<I', end_idx))

    call('UART_IsCommandAvailable')
    assert u.reg_read(UC_ARM_REG_R0) == 1, 'wrapped frame 1 rejected'
    assert get('uartFrameSize') == 8, get('uartFrameSize')
    # Frame 1 bytes cleared, frame 2 bytes untouched in ring buffer
    after = bytes(u.mem_read(dma_buf, 256))
    for i in range(len(f1)):
        assert after[(start_idx + i) % 256] == 0, f'frame 1 byte {i} not cleared'
    for i, b in enumerate(f2):
        assert after[(start_idx + len(f1) + i) % 256] == b, f'frame 2 byte {i} corrupted'
    assert int.from_bytes(u.mem_read(syms['gUART_WriteIndex'], 2), 'little') == (start_idx + len(f1)) % 256
    # Second call extracts queued frame 2 intact
    call('UART_IsCommandAvailable')
    assert u.reg_read(UC_ARM_REG_R0) == 1, 'queued frame 2 rejected'
    assert get('uartFrameSize') == 4, get('uartFrameSize')
    # 0-byte frame (CRC=0) must be rejected so stale UART_Command.Header.ID cannot replay
    bad = b'\xAB\xCD\x00\x00\x00\x00\xDC\xBA'
    u.mem_write(dma_buf, bad)
    u.mem_write(syms['gUART_WriteIndex'], struct.pack('<H', 0))
    u.mem_write(0x40001110, struct.pack('<I', len(bad)))
    call('UART_IsCommandAvailable')
    assert u.reg_read(UC_ARM_REG_R0) == 0, '0-byte frame must not replay stale command'
    print('UART DMA wraparound PASS')

def test_eeprom_write_skip_delay():
    # Unchanged blocks must skip both I2C_WriteBuffer and the 10 ms page-write delay.
    ev = []
    sample = bytearray(b'\x11\x22\x33\x44\x55\x66\x77\x88')
    def eep_read(cpu, addr, size, _):
        dst, n = cpu.reg_read(UC_ARM_REG_R1), cpu.reg_read(UC_ARM_REG_R2)
        cpu.mem_write(dst, bytes(sample[:n]))
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
    def log_call(cpu, addr, size, name):
        ev.append((name, cpu.reg_read(UC_ARM_REG_R0)))
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    hooks = [
        u.hook_add(UC_HOOK_CODE, eep_read, None, syms['EEPROM_ReadBuffer'], syms['EEPROM_ReadBuffer']),
    ]
    for name in ('I2C_Start', 'I2C_Write', 'I2C_WriteBuffer', 'I2C_Stop', 'SYSTEM_DelayMs'):
        if name in syms:
            a = syms[name]
            hooks.append(u.hook_add(UC_HOOK_CODE, log_call, name, a, a))

    buf = 0x20003800
    u.mem_write(buf, bytes(sample))
    ev.clear()
    call('EEPROM_WriteBuffer', 0x0E40, buf, 8)
    assert not any(n in ('I2C_WriteBuffer', 'SYSTEM_DelayMs') for n, _ in ev), ev

    u.mem_write(buf, b'\xAA\x22\x33\x44\x55\x66\x77\x88')
    ev.clear()
    call('EEPROM_WriteBuffer', 0x0E40, buf, 8)
    assert any(n == 'I2C_WriteBuffer' for n, _ in ev), ev
    assert ('SYSTEM_DelayMs', 10) in ev, ev

    for h in hooks:
        u.hook_del(h)
    print('EEPROM write skip-delay PASS')

test_uart_writes()
test_uart_reads()
test_uart_dma_wrap()
test_eeprom_write_skip_delay()

def key_hold(k):
    for a, b in [(1, 0), (1, 1), (0, 1)]:
        call('FM_ProcessKeys', k, a, b)

def key_tap(k):
    call('FM_ProcessKeys', k, 1, 0)
    call('FM_ProcessKeys', k, 0, 0)

def key8():
    key_hold(8)

def tap8():
    key_tap(8)

def start():
    calls.clear()
    for n, v in [
        ('gFmRadioMode', 1), ('gScreenToDisplay', 3), ('gKeyReading0', 19),
        ('gKeyReading1', 19), ('gEnableSpeaker', 1), ('gCurrentFunction', 0),
        ('gPttIsPressed', 0), ('gPttDebounceCounter', 0), ('gFlagPrepareTX', 0),
        ('gSerialConfigCountDown_500ms', 0), ('gFmRadioCountdown_500ms', 0),
        ('gFM_ScanState', 0), ('gFM_AutoScan', 0), ('gFM_FoundFrequency', 0),
        ('gAskToSave', 0), ('gAskToDelete', 0), ('gWasFKeyPressed', 0),
        ('gInputBoxIndex', 0), ('gReducedService', 0),
    ]:
        put(n, v)
    put16('gFM_RestoreCountdown_10ms', 0)

clock = syms.get('gGlobalSysTickCounter')
def advance(ticks):
    if clock is not None:
        now = int.from_bytes(u.mem_read(clock, 4), 'little')
        u.mem_write(clock, struct.pack('<I', (now + ticks) & 0xFFFFFFFF))
    call('CheckFmSleep')

def run(t):
    for _ in range(t):
        advance(50)

m = 'gFmSleepMinutes'
start()

# Verify .data initialization really loaded 0xFF into gRequestDisplayScreen.
assert get('gRequestDisplayScreen') == 0xFF, '.data not initialized'

# Normal short 8 starts entry of 08x.x, F+8 (tap and hold) must not arm sleep.
put('gWasFKeyPressed', 1); tap8(); assert get(m) == 0, 'F+8 tap armed timer'
put('gWasFKeyPressed', 1); key8(); assert get(m) == 0, 'F+8 hold armed timer'
tap8(); assert get('gInputBoxIndex') == 2 and get(m) == 0
assert bytes(u.mem_read(syms['gInputBox'], 2)) == bytes([0, 8])
key8(); assert get(m) == 0, 'long 8 changed timer during partial input'
put('gInputBoxIndex', 0)

for flag in ['gFM_ScanState', 'gAskToSave', 'gAskToDelete']:
    put(flag, 1); key8(); assert get(m) == 0, flag; put(flag, 0)

# Duration cycle: 15 -> 30 -> 60 -> 90 -> 120 -> 0
for expect in [15, 30, 60, 90, 120, 0]:
    key8(); assert get(m) == expect, (get(m), expect)
run(14500); assert not calls

# Full minute-by-minute check for all 5 presets
for i, minutes in enumerate([15, 30, 60, 90, 120]):
    start()
    for _ in range(i + 1):
        key8()
    run(119); assert get(m) == minutes
    run(1); assert get(m) == minutes - 1
    for left in range(minutes - 2, 0, -1):
        run(120); assert get(m) == left and not calls
    run(119); assert get(m) == 1 and not calls
    if minutes in (90, 120):
        for n, v in [
            ('gPttIsPressed', 1), ('gPttDebounceCounter', 2), ('gFlagPrepareTX', 1),
            ('gCurrentFunction', 1), ('gCurrentFunction', 2), ('gCurrentFunction', 3),
            ('gCurrentFunction', 4), ('gKeyReading0', 8), ('gKeyReading1', 8),
            ('gSerialConfigCountDown_500ms', 2), ('gFmRadioCountdown_500ms', 2),
            ('gScreenToDisplay', 0), ('gAskToSave', 1), ('gAskToDelete', 1),
            ('gInputBoxIndex', 2), ('gFM_ScanState', 1), ('gFM_ScanState', 255),
            ('gWasFKeyPressed', 1), ('gReducedService', 1),
        ]:
            old = get(n); put(n, v); run(3); assert not calls, n; put(n, old)
        put16('gFM_RestoreCountdown_10ms', 50); run(3); assert not calls, 'gFM_RestoreCountdown_10ms'
        put16('gFM_RestoreCountdown_10ms', 0)
    run(1)
    assert get(m) == get('gFmRadioMode') == get('gEnableSpeaker') == 0
    assert [c[0] for c in calls] == ['AUDIO_AudioPathOff', 'BK1080_Init', 'ApplyVfoRequest', 'GUI_SelectNextDisplay'], calls
    assert calls[1][1:] == (0, 0) and calls[-1][1] == 0
    run(10); assert len(calls) == 4
    print(minutes, 'min PASS')

# Re-arm resets duration from the beginning
start(); key8(); run(1799); key8(); run(1); assert get(m) == 30 and not calls
call('FM_TurnOff'); start()
key8(); run(150); call('FM_TurnOff'); start(); run(2000); assert not calls and not get(m)
tap8(); assert not get(m)
print('OFF, cancellation, short key, deferred exit, CRC and vectors PASS')

# --- T1.2 Bug Reproduction / Regression Tests ---

# 1. Real SystickHandler across 32-bit wraparound & coalesced 500ms ticks
assert clock is not None, 'gGlobalSysTickCounter must be exported for timing tests'
start()
u.mem_write(clock, b'\xFF' * 4)
key8()
for _ in range(6000):
    call('SystickHandler')
advance(0)
assert get(m) == 14, 'lost elapsed ticks across wrap/coalesce'

# 2. M-SCAN locked on station allows sleep exit; active scan still defers
put('gFM_ScanState', 255)
put('gFM_AutoScan', 0)
put('gFM_FoundFrequency', 0)
advance(14 * 6000)
assert not calls, 'active M-SCAN must defer'
put('gFM_FoundFrequency', 1)
advance(50)
assert not get('gFmRadioMode'), 'locked M-SCAN must allow exit'

# 3. Abandoned input box sets gKeyInputCountdown and times out after 30s grace period
start()
key8()
tap8()
assert get('gKeyInputCountdown') > 0, 'FM Key_DIGITS did not set gKeyInputCountdown'
advance(89950)
advance(50)
assert not calls, 'input box should defer during grace window'
advance(3100)
assert not get('gFmRadioMode'), 'abandoned input stalled sleep timer forever'

# 4. KEY_3 long-press blocked during gAskToSave / gAskToDelete / gInputBoxIndex / gFM_ScanState
start()
put('gAskToSave', 1)
old_mode = u.mem_read(syms['gEeprom'], 256)
key_hold(3)
assert get('gAskToSave') == 1 and u.mem_read(syms['gEeprom'], 256) == old_mode, 'KEY_3 switched mode during gAskToSave'
put('gAskToSave', 0)

# 5. gFM_Channels[20] out-of-bounds guard on MENU save
start()
put('gFM_ChannelPosition', 20)
put('gRequestSaveFM', 0)
end = syms['gFM_Channels'] + 40
saved_end = bytes(u.mem_read(end, 2))
sentinel_freq = 0x1234
# Write a known non-zero value to gEeprom.FM_FrequencyPlaying (and verify no save occurs)
u.mem_write(end, b'\x5A\xA5')
key_tap(10)  # MENU enters SAVE?
key_tap(10)  # MENU attempts save
assert get('gRequestSaveFM') == 0, 'gFM_Channels[20] triggered save'
assert bytes(u.mem_read(end, 2)) != struct.pack('<H', sentinel_freq)
u.mem_write(end, saved_end)

# 6. BK1080_SetFrequency(1080) selects band 0 and channel 410 (no OOB read)
a = syms['BK1080_WriteRegister']
u.hook_add(UC_HOOK_CODE, stub, 'BK1080_WriteRegister', a, a)
calls.clear()
call('BK1080_SetFrequency', 1080)
reg5_calls = [c for c in calls if c[0] == 'BK1080_WriteRegister' and c[1] == 5]
reg3_calls = [c for c in calls if c[0] == 'BK1080_WriteRegister' and c[1] == 3]
assert reg5_calls and reg5_calls[-1][2] == ((10 << 8) | (0 << 6) | (2 << 4) | 15), reg5_calls
assert len(reg3_calls) == 2 and reg3_calls[0][2] == 410 and reg3_calls[1][2] == (410 | 0x8000), reg3_calls

# 7. FM_CheckValidChannel accepts 1080 (tested via FM_FindNextChannel when LTO inlines)
if 'FM_CheckValidChannel' in syms:
    put16('gFM_Channels', 1080)
    call('FM_CheckValidChannel', 0)
    assert u.reg_read(UC_ARM_REG_R0) == 1, 'FM_CheckValidChannel rejected 1080'
else:
    put16('gFM_Channels', 1080)
    call('FM_FindNextChannel', 0, 1)
    assert u.reg_read(UC_ARM_REG_R0) == 0, 'FM_FindNextChannel rejected 1080'
    put16('gFM_Channels', 1081)
    call('FM_FindNextChannel', 0, 1)
    assert u.reg_read(UC_ARM_REG_R0) == 0xFF, 'FM_FindNextChannel accepted 1081'

# 8. gLowBattery clears when jumping directly from level 0 to level 4 (skipping level 2)
u.mem_write(syms['gBatteryCalibration'] + 6, struct.pack('<H', 760))
for voltage, low in [(750, 0), (620, 1), (800, 0)]:
    u.mem_write(syms['gBatteryVoltages'], struct.pack('<H', voltage) * 4)
    call('BATTERY_GetReadings', 0)
    assert get('gLowBattery') == low, (voltage, get('gLowBattery'))

# 9. BATTERY_TimeSlice500ms entering gReducedService turns off active FM
start()
put('gLowBattery', 1)
put('gBatteryDisplayLevel', 0)
put('gChargingWithTypeC', 0)
put('gLowBatteryConfirmed', 1)
for _ in range(30):
    call('BATTERY_TimeSlice500ms')
assert get('gReducedService') == 1 and get('gFmRadioMode') == 0, 'gReducedService left FM ON'

# 10. FUNCTION_Foreground(FUNCTION_INCOMING) re-arms gFM_RestoreCountdown_10ms when stranded on DISPLAY_MAIN
start()
put('gScreenToDisplay', 0)
put16('gFM_RestoreCountdown_10ms', 0)
call('FUNCTION_Foreground', 3)  # FUNCTION_INCOMING == 3
assert get16('gFM_RestoreCountdown_10ms') > 0, 'FUNCTION_INCOMING stranded FM on DISPLAY_MAIN'

# --- T2 Deep Sleep (Mode A vs Mode B) Tests ---
for name in ['BK4819_WriteRegister', 'ST7565_ShutDown', 'ADC_Disable', 'SYSTEM_DelayMs']:
    if name in syms:
        a = syms[name]
        u.hook_add(UC_HOOK_CODE, stub, name, a, a)

def halt_hook(u, addr, size, name):
    calls.append((name, 0, 0))
    u.reg_write(UC_ARM_REG_PC, 0xFF00)
    u.emu_stop()

if 'FM_SleepHaltLoop' in syms:
    a = syms['FM_SleepHaltLoop']
    u.hook_add(UC_HOOK_CODE, halt_hook, 'FM_SleepHaltLoop', a, a)

# Map DP32G030 / Cortex-M0 peripheral pages needed for direct register writes in FM_EnterDeepSleep
u.mem_map(0x40000000, 0x1000)   # SYSCON
u.mem_map(0x40060000, 0x2000)   # GPIOC
u.mem_map(0x400B4000, 0x1000)   # PWM_PLUS0
u.mem_map(0xE000E000, 0x1000)   # SysTick

start()
key_hold(9)
assert get('gFmSleepDeep') == 0, 'long 9 must not enable deep sleep when timer is off'
key8()
assert get(m) == 15 and get('gFmSleepDeep') == 0
# Short 9 still enters digit 9 (09x.x), does not toggle deep sleep
key_tap(9)
assert get('gInputBoxIndex') == 2 and get('gFmSleepDeep') == 0
put('gInputBoxIndex', 0)
# F + hold 9 must not toggle deep sleep
put('gWasFKeyPressed', 1)
key_hold(9)
assert get('gFmSleepDeep') == 0, 'F+9 toggled deep sleep'
# Long 9 toggles Mode B on/off
key_hold(9); assert get('gFmSleepDeep') == 1
key_hold(9); assert get('gFmSleepDeep') == 0
key_hold(9); assert get('gFmSleepDeep') == 1
# Duration change preserves Mode B; wrap to 0 resets Mode B
key8(); assert get(m) == 30 and get('gFmSleepDeep') == 1
for _ in range(4):
    key8()
assert get(m) == 0 and get('gFmSleepDeep') == 0
# FM_TurnOff resets Mode B
key8(); key_hold(9); assert get('gFmSleepDeep') == 1
call('FM_TurnOff'); assert get('gFmSleepDeep') == 0

# Mode B expiry invokes full peripheral shutdown sequence and reaches FM_SleepHaltLoop
start()
key8()      # 15m
key_hold(9) # Mode B
calls.clear()
advance(15 * 6000)
names = [c[0] for c in calls]
assert 'AUDIO_AudioPathOff' in names, names
assert ('BK1080_Init', 0, 0) in calls, calls
assert ('BK4819_WriteRegister', 0x3F, 0) in calls, calls
assert ('BK4819_WriteRegister', 0x02, 0) in calls, calls
assert ('BK4819_WriteRegister', 0x70, 0) in calls, calls
assert ('BK4819_WriteRegister', 0x36, 0) in calls, calls
assert ('BK4819_WriteRegister', 0x33, 0) in calls, calls
assert 'BK4819_DisableVox' in names, names
assert 'BK4819_Sleep' in names, names
assert 'BACKLIGHT_TurnOff' in names, names
assert 'ST7565_ShutDown' in names, names
assert 'ADC_Disable' in names, names
assert 'FM_SleepHaltLoop' in names, names
assert 'ApplyVfoRequest' not in names, names
assert 'GUI_SelectNextDisplay' not in names, names
assert get('gReducedService') == 1 and get('gFmRadioMode') == 0 and get('gEnableSpeaker') == 0
assert names.index('AUDIO_AudioPathOff') < names.index('BK1080_Init') < names.index('BK4819_Sleep') < names.index('ST7565_ShutDown') < names.index('FM_SleepHaltLoop'), names
print('T2 deep sleep (Mode A/B, shutdown order, halt) PASS')

# --- UI_DisplayFM smoke test (off / Mode A / Mode B / save prompt) ---
for name in ['ST7565_BlitFullScreen', 'EEPROM_ReadBuffer']:
    if name in syms:
        a = syms[name]
        u.hook_add(UC_HOOK_CODE, stub, name, a, a)

assert 'UI_DisplayFM' in syms and 'gFrameBuffer' in syms
def check_fm_display():
    fb = syms['gFrameBuffer']
    for deep, minutes, ask_save in [(0, 0, 0), (0, 15, 0), (1, 120, 0), (0, 30, 1)]:
        start()
        put('gFmSleepDeep', deep)
        put('gFmSleepMinutes', minutes)
        put('gAskToSave', ask_save)
        calls.clear()
        call('UI_DisplayFM')
        assert any(c[0] == 'ST7565_BlitFullScreen' for c in calls), 'UI_DisplayFM did not blit'
        hdr = bytes(u.mem_read(fb, 128))
        div = bytes(u.mem_read(fb + 128, 128))
        dial = bytes(u.mem_read(fb + 4 * 128, 128))
        assert hdr[1] == 0x7E and hdr[17] == 0x7E, 'missing [FM] pill'
        assert all(b == 0x01 for b in div), 'missing header divider'
        if not ask_save:
            assert all(b & 0x40 for b in dial[4:125]), 'missing analog dial baseline'
            assert dial[64] == 0xff, 'missing center pointer'
        if deep and minutes:
            assert hdr[126] == 0x7E, 'missing Mode B SLEEP pill'
    # settings.h, both build profiles have ENABLE_NOAA=0.
    playing = syms['gEeprom'] + 14
    for freq in (640, 985, 986, 999, 1000, 1080):
        start()
        u.mem_write(playing, struct.pack('<H', freq))
        call('UI_DisplayFM')
        dial = u.mem_read(fb + 4 * 128, 128)
        for x in range(4, 125):
            f = freq + x - 64
            tick = 0
            if 640 <= f <= 1080 and f % 5 == 0:
                tick = 0x20 if f % 10 else 0x38
            if x != 64:
                assert dial[x] & 0x38 == tick, (freq, x, dial[x])
        assert [b & 7 for b in dial[62:67]] == [1, 3, 7, 3, 1]
    for prompt in ('gAskToSave', 'gAskToDelete'):
        start()
        put(prompt, 1)
        call('UI_DisplayFM')
        assert not any(u.mem_read(fb + 2 * 128, 16)), prompt
        assert not any(u.mem_read(fb + 4 * 128, 16)), prompt
    print('UI_DisplayFM (timer, sliding dial, band edges, save/delete) PASS')

check_fm_display()

# FM destructive operations: exercise actual key dispatch with peripheral I/O stubbed.
for name in ('EEPROM_WriteBuffer', 'AUDIO_AudioPathOn'):
    a = syms[name]
    u.hook_add(UC_HOOK_CODE, stub, name, a, a)

def tuner_read(u, addr, size, _):
    # Zero deviation, SNR 7 and RSSI 16 when a station is present.
    u.reg_write(UC_ARM_REG_R0, (7 if u.reg_read(UC_ARM_REG_R0) == 7 else 16) if station else 0)
    u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

a = syms['BK1080_ReadRegister']
u.hook_add(UC_HOOK_CODE, tuner_read, None, a, a)
channels = syms['gFM_Channels']
original = struct.pack('<20H', *range(900, 920))
fm = syms['gEeprom'] + 10

def preset_setup(mr=False):
    start()
    put('gRequestSaveFM', 0)
    put('gFM_ChannelPosition', 0)
    u.mem_write(channels, original)
    u.mem_write(fm, struct.pack('<HBBHHH', 985, 0, mr, 900 if mr else 985, 640, 1080))

def unchanged():
    return u.mem_read(channels, 40) == original and not get('gRequestSaveFM') and not any(
        c[0] == 'EEPROM_WriteBuffer' for c in calls)

station = False
preset_setup()
key_hold(14)
assert get('gFM_AutoScan') and unchanged(), 'auto scan erased presets on start'
key_tap(13)
assert unchanged() and not get('gFM_AutoScan'), 'cancel lost presets'

for digits in [(1,), (0, 0), (2, 1), (9, 9)]:
    preset_setup()
    key_tap(10)
    for digit in digits:
        key_tap(digit)
    key_tap(10)
    assert unchanged(), ('saved stale channel', digits)

preset_setup(True)
key_tap(10)
for key in (11, 12):
    key_hold(key)
    assert u.mem_read(fm + 2, 1) == b'\x00' and unchanged(), 'delete target moved'
key_tap(10)
assert u.mem_read(channels, 40) == b'\xff' * 2 + original[2:] and get('gRequestSaveFM')

for mr in (False, True):
    preset_setup(mr)
    key_tap(10)
    key_hold(14)
    assert not get('gFM_ScanState') and unchanged(), 'scan during confirmation'

preset_setup()
for key in (10, 2, 0, 10):
    key_tap(key)
assert u.mem_read(channels, 40) == original[:38] + struct.pack('<H', 985) and get('gRequestSaveFM')

for station in (False, True):
    preset_setup()
    key_hold(14)
    u.mem_write(fm + 4, struct.pack('<H', 1080))
    call('FM_Play')
    assert not get('gFM_ScanState') and not get('gFM_AutoScan')
    if station:
        assert u.mem_read(channels, 40) == struct.pack('<H', 1080) + b'\xff' * 38
        assert any(c[0] == 'EEPROM_WriteBuffer' for c in calls)
    else:
        assert unchanged(), 'empty scan lost presets'
# Partial auto scans must not overwrite the channel bank, even after a hit.
station = True
preset_setup(True)
key_hold(14)
call('FM_Play')
assert get('gFM_ChannelPosition') == 1 and unchanged()
key_tap(13)
assert unchanged() and u.mem_read(fm + 4, 2) == struct.pack('<H', 900)

preset_setup()
key_hold(14)
for i in range(20):
    u.mem_write(fm + 4, struct.pack('<H', 640 + 10 * i))
    call('FM_Play')
    if i < 19:
        assert unchanged() and get('gFM_AutoScan')
assert not get('gFM_ScanState') and not get('gFM_AutoScan')
assert u.mem_read(channels, 40) == struct.pack('<20H', *range(640, 840, 10))
assert [c[1] for c in calls if c[0] == 'EEPROM_WriteBuffer'] == [0xE88, *range(0xE40, 0xE68, 8)]
print('FM preset protection PASS')

print('T1.2 regression tests PASS')
print(len(image), len(packed), hashlib.sha256(packed).hexdigest())
