"""Apply reviewed Asian v0 Simplified Chinese touch instructions to a separate CPK."""
import argparse
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / '.m0/nx2android/nxnative/dm/gfx/tools'))
import cpk


def table(stream, start):
    stream.seek(start + 8)
    size, = struct.unpack('<I', stream.read(4))
    stream.seek(start + 16)
    raw = stream.read(size)
    masked = not raw.startswith(b'@UTF')
    data = bytearray(cpk.unmask(raw) if masked else raw)
    return data, masked


def field(data, row, name):
    rows, strings, _, _, count, width = struct.unpack_from('>HIIIHH', data, 10)
    pos, offset = 32, 0
    for _ in range(count):
        flag, idx = struct.unpack_from('>BI', data, pos)
        pos += 5
        fmt = {0:'B', 1:'b', 2:'H', 3:'h', 4:'I', 5:'i', 6:'Q', 7:'q', 8:'f', 10:'I', 11:'Q'}[flag & 15]
        size = struct.calcsize('>'+fmt)
        start = 8 + strings + idx
        key = data[start:data.index(0,start)].decode()
        storage = flag & 0xf0
        if key == name and storage in (0x30,0x50):
            return (pos if storage == 0x30 else 8+rows+row*width+offset), '>'+fmt
        if storage == 0x30: pos += size
        if storage == 0x50: offset += size
    raise ValueError(name)


def update(data, row, name, old, new):
    at, fmt = field(data,row,name)
    assert struct.unpack_from(fmt,data,at)[0] == old
    struct.pack_into(fmt,data,at,new)


# The zero-delimited record ordinal is the game's message ID. Both the
# original ordinal and the byte position remain unchanged after repacking.
REPLACEMENTS = {
    'Fms/ScriptText.fms': {
        544: (('按@#(100)来解除锁定', '确认解除锁定'),),
        548: (('然后按@#(100)进行选择', '再轻点屏幕确认。'),),
        549: (('打开菜单后，请按@#(100)选择', '打开菜单后，轻点列表中的'),),
        550: (('请选择', '轻点'), ('然后用', '再点')),
        551: (('请用@#(14)移动攻击范围，尽可能攻击到更多敌人吧', '轻点战场调整攻击范围，尽量覆盖更多敌人'),),
        552: (('然后用@#(14)进行移动并打倒眼前的敌人吧', '点战场定位，双指拖动调方向'),),
        555: (('用@#(14)将光标移动至想要前往的地点\n按@#(100)即可开始移动',
               '轻点目的地移动光标\n再点一次，开始移动'),),
        558: (('用@#(29)可以切换操作单位', '点侧边切换机兵'),),
        565: (('按@#(2)打开菜单，试试看使用超维度技能', '点右侧“超维度”，试着使用'),),
        566: (('按@#(2)打开超维度菜单，试试看使用', '点右侧“超维度”，试着使用'),),
        572: (('用@#(29)选中冬坂，试着从', '切换到冬坂，再从'),),
        585: (('按@#(100)进行分配', '确认分配'), ('按@#(100)“出击”', '选择“出击”')),
        589: (('@#(100)：兵装解锁', '解锁兵装'),),
        598: (('用@#(29)可以切换操作角色', '点侧边切换机兵'),),
        23787: (('@#(100) 继续', '轻点继续'),),
        23788: (('按@#(100)开始战斗', '轻点开始战斗'),),
    },
    'Fms/SysMsg.fms': {
        143: (('按@#(100)可解锁', '确认后解锁'),),
        161: (('使用@#(19)进行缩放', '双指开合缩放'),),
        181: (('思考云图操作', '云图手柄操作'),),
        182: (('方向键操作', '手柄方向键'),),
        183: (('方向键操作', '手柄方向键'),),
        207: (('按第１次按键完整显示当前对话，\n按第２次按键显示下一句对话',
               '点一下显示整句，再点一下继续下一句'),),
        208: (('按１次按键完整显示当前对话，\n同时显示下一句对话',
               '点一下，显示整句并继续下一句'),),
        209: (('自动显示下一句对话\n（※对话中可按@#(7)进行切换）',
               '自动播放对白\n点右侧“自动播放”切换'),),
        211: (('使用@#(21)操作思考云图', '右摇杆选词\n触屏点词'),),
        212: (('使用@#(14)操作思考云图\n在此期间，改用@#(21)操作角色',
               '手柄左摇杆选词，右摇杆移动\n触屏点词或拖动'),),
        213: (('开启思考云图时，用@#(30)\n操作角色移动', '手柄方向键移动\n触屏拖动'),),
        214: (('开启思考云图时，用@#(30)\n选择关键词', '手柄方向键选词\n触屏点词'),),
        217: (('设置在战斗中用@#(6)、@#(7)\n调整镜头倍率时的缩放速度', '设置战斗中双指缩放时的速度'),),
        218: (('设置在战斗中用@#(6)\n最多可以将镜头拉到多远', '设置战斗镜头最多能拉到多远'),),
        219: (('设置在战斗中用@#(7)\n最多可以将镜头拉到多近', '设置战斗镜头最多能拉到多近'),),
        344: (('@#(100)发动', '点目标发动'), ('@#(101)取消', '返回')),
        379: (('@#(100)装备', '装备'),),
        382: (('@#(100)解锁', '解锁'),),
        383: (('@#(100)强化', '强化'),),
        384: (('@#(100)解锁', '解锁'),),
        399: (('按@#(100)解除锁定', '确认解除锁定'),),
        445: (('@#(100)解锁 %d', '解锁 %d'),),
        447: (('@#(100)装备', '装备'),),
        505: (('按@#(40)解除暂停', '点左侧继续战斗'),),
        572: (('用@#(21)移动方向', '双指拖动调方向'),),
        573: (('用@#(14)指定攻击地点', '轻点战场选攻击地点'),),
        575: (('用@#(14)指定设置位置', '轻点战场选设置位置'),),
        576: (('用@#(14)移动', '点图定位'),),
        577: (('用@#(6)@#(7)拉近・拉远镜头', '双指张开或捏合缩放镜头'),),
        578: (('@#(40)暂停   @#(6)@#(7)镜头缩放  @#(19)镜头角度',
               '点左侧暂停 双指缩放 双指拖动视角'),),
    },
    'Fms/Tips.fms': {
        1: (('可以通过按下@#(2)开启', '点右侧打开'),),
        4: (('使用@#(14)控制角色', '拖动屏幕移动角色'),
            ('按下@#(100)可与他人对话', '靠近后轻点人物对话'),),
        5: (('开启@#(2)思考云图，就', '点右侧思考云图，再点'),
            ('一词进行思考', '进行思考'),),
        7: (('如果存在可使用的关键词，\n在目标角色上方会显示 @#(38)',
             '关键词下显示角色名时，\n轻点关键词即可对该角色使用'),),
        8: (('开启@#(2)思考云图，将', '打开思考云图，点'),
            ('一词对柴使用', '对柴使用'),),
        9: (('按下@#(200)可显示对话履历，按下@#(5)可快进',
             '点“对话履历”，长按“切词／快进”快进'),),
        10: (('关于操作方法，可开启@#(22)系统菜单中的',
              '操作方法见系统菜单中的'),),
        14: (('与柴@#(100)对话', '与柴对话'),),
        15: (('@c(15)屏幕右上@/c的条状标志代表尚未查看的关键词活动数目',
              '点@c(15)右上角@/c条形图，打开云图查看未读关键词'),),
        16: (('移动中按下@#(101)键可高速移动', '向左右拉远手指可跑动'),),
        18: (('按下@#(3)可开启@c(10)故事导图@/c，在此可查看',
              '点左侧@c(10)“故事导图”@/c，查看'),),
    },
}


def replace_messages(data, replacements):
    magic, _, header_size, _, _, count, *_ = struct.unpack_from('<4s7I', data)
    assert magic == b'FMSB'
    start = header_size + 8 * count
    records = data[start:].split(b'\0')
    for index, changes in replacements.items():
        original = records[index]
        changed = original
        for old, new in changes:
            old = old.encode()
            assert changed.count(old) == 1, (index, old)
            changed = changed.replace(old, new.encode(), 1)
        # Spaces preserve offsets without introducing empty records.
        assert len(changed) <= len(original), index
        records[index] = changed.ljust(len(original), b' ')
    updated = data[:start] + b'\0'.join(records)
    assert len(updated) == len(data)
    assert b'@#(100)' not in updated
    assert [i for i, b in enumerate(updated) if not b] == [i for i, b in enumerate(data) if not b]
    return updated


def patch(source, dest):
    if source.resolve() == dest.resolve():
        raise ValueError('output must be a separate archive')
    entries = cpk.files(source)
    updates = {}
    for row, entry in enumerate(entries):
        if entry[0] in REPLACEMENTS:
            updates[row] = replace_messages(cpk.read(source, entry), REPLACEMENTS[entry[0]])
    assert len(updates) == len(REPLACEMENTS)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        work = Path(temp) / 'patched.cpk'
        if sys.platform == 'darwin':
            subprocess.run(['cp', '-c', source, work], check=True)
        else:
            shutil.copyfile(source, work)
        work.chmod(work.stat().st_mode | stat.S_IWUSR)
        with work.open('r+b') as f:
            header, hm = table(f, 0)
            _, (meta,) = cpk.utf(bytes(header))
            toc = meta['TocOffset']
            index, im = table(f, toc)
            tail = meta['EtocOffset']
            assert tail == meta['ContentOffset'] + meta['ContentSize'] and not meta.get('ItocOffset')
            f.seek(tail)
            footer = f.read()
            f.seek(tail)
            payload_growth = 0
            stored_growth = 0
            base = min(toc, meta['ContentOffset'])
            for row, data in updates.items():
                _, offset, stored, unpacked = entries[row]
                assert len(data) == unpacked
                span = (len(data) + 2047) // 2048 * 2048
                update(index, row, 'FileOffset', offset-base, tail+payload_growth-base)
                update(index, row, 'FileSize', stored, len(data))
                f.write(data)
                f.write(bytes(span-len(data)))
                payload_growth += span
                stored_growth += unpacked-stored
            f.write(footer)
            update(header, 0, 'EtocOffset', tail, tail+payload_growth)
            update(header, 0, 'ContentSize', meta['ContentSize'], meta['ContentSize']+payload_growth)
            update(header, 0, 'EnabledDataSize', meta['EnabledDataSize'], meta['EnabledDataSize']+stored_growth)
            for pos, data, masked in ((0, header, hm), (toc, index, im)):
                f.seek(pos+16)
                f.write(cpk.unmask(data) if masked else data)
        final = cpk.files(work)
        assert len(final) == len(entries)
        for row, entry in enumerate(final):
            if row in updates:
                assert cpk.read(work, entry) == updates[row]
            else:
                assert entry == entries[row]
        os.replace(work, dest)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    patch(args.source,args.output)
