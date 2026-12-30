from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE
from unicorn.arm_const import *
from pathlib import Path
import subprocess,struct,binascii,hashlib
root=Path(__file__).resolve().parent
elf=root/'firmware'
image=(root/'firmware.bin').read_bytes()
packed=(root/'packed.bin').read_bytes()
assert len(image)<=60*1024 and len(packed)==len(image)+18
assert binascii.crc_hqx(packed[:-2],0)==int.from_bytes(packed[-2:],'little')
sp,pc=struct.unpack_from('<II',image)
assert 0x20003000<=sp<=0x20004000 and pc&1 and pc<len(image)
syms={}
for line in subprocess.check_output(['arm-none-eabi-nm',str(elf)],text=True).splitlines():
 f=line.split()
 if len(f)==3:syms[f[2].split('.')[0]]=int(f[0],16)
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
u.mem_map(0,65536);u.mem_write(0,image);u.mem_map(0x20000000,16384)
calls=[]
def stub(u,addr,size,name):
 calls.append((name,u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)))
 u.reg_write(UC_ARM_REG_PC,u.reg_read(UC_ARM_REG_LR))
for name in ['AUDIO_AudioPathOff','BK1080_Init','ApplyVfoRequest','GUI_SelectNextDisplay']:
 a=syms[name];u.hook_add(UC_HOOK_CODE,stub,name,a,a)
def put(n,v):u.mem_write(syms[n],bytes([v]))
def get(n):return u.mem_read(syms[n],1)[0]
def call(n,*args):
 for reg,v in zip([UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2],args):u.reg_write(reg,v)
 u.reg_write(UC_ARM_REG_SP,sp);u.reg_write(UC_ARM_REG_LR,0xff01)
 u.emu_start(syms[n]|1,0xff00,count=3000)
 assert u.reg_read(UC_ARM_REG_PC)==0xff00,n
def key8():
 for a,b in [(1,0),(1,1),(0,1)]:call('FM_ProcessKeys',8,a,b)
def start():
 calls.clear()
 for n,v in [('gFmRadioMode',1),('gScreenToDisplay',3),('gKeyReading1',19),('gEnableSpeaker',1),('gCurrentFunction',0)]:put(n,v)
def run(t):
 for _ in range(t):call('CheckFmSleep')
m='gFmSleepMinutes'
start()
# A normal 8 starts entry of 08x.x, and a prefixed tap must not arm sleep.
def tap8():
 call('FM_ProcessKeys',8,1,0)
 call('FM_ProcessKeys',8,0,0)
put('gWasFKeyPressed',1);tap8();assert get(m)==0,'F+8 armed timer'
tap8();assert get('gInputBoxIndex')==2 and get(m)==0
assert bytes(u.mem_read(syms['gInputBox'],2))==bytes([0,8])
key8();assert get(m)==0,'long 8 changed timer during partial input'
put('gInputBoxIndex',0)
for flag in ['gFM_ScanState','gAskToSave','gAskToDelete']:
 put(flag,1);key8();assert get(m)==0,flag;put(flag,0)
for expect in [15,30,60,90,120,0]:
 key8();assert get(m)==expect,(get(m),expect)
run(14500);assert not calls
for i,minutes in enumerate([15,30,60,90,120]):
 start()
 for _ in range(i+1):key8()
 run(119);assert get(m)==minutes
 run(1);assert get(m)==minutes-1
 for left in range(minutes-2,0,-1):
  run(120);assert get(m)==left and not calls
 run(119);assert get(m)==1 and not calls
 if minutes in (90,120):
  for n,v in [('gPttIsPressed',1),('gCurrentFunction',1),('gCurrentFunction',2),('gCurrentFunction',3),('gCurrentFunction',4),('gKeyReading1',8),('gScreenToDisplay',0),('gAskToSave',1),('gAskToDelete',1),('gInputBoxIndex',2),('gFM_ScanState',1),('gFM_ScanState',255),('gWasFKeyPressed',1)]:
   old=get(n);put(n,v);run(3);assert not calls,n;put(n,old)
 run(1);assert get(m)==get('gFmRadioMode')==get('gEnableSpeaker')==0
 assert [c[0] for c in calls]==['AUDIO_AudioPathOff','BK1080_Init','ApplyVfoRequest','GUI_SelectNextDisplay'],calls
 assert calls[1][1:]==(0,0) and calls[-1][1]==0
 run(10);assert len(calls)==4
 print(minutes,'min PASS')
start();key8();run(1799);key8();run(1);assert get(m)==30 and not calls
call('FM_TurnOff');start()
key8();run(150);call('FM_TurnOff');start();run(2000);assert not calls and not get(m)
call('FM_ProcessKeys',8,1,0);call('FM_ProcessKeys',8,0,0);assert not get(m)
print('OFF, cancellation, short key, deferred exit, CRC and vectors PASS')
print(len(image),len(packed),hashlib.sha256(packed).hexdigest())
