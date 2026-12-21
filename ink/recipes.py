"""Editable recipes expand to ordinary portable documents. No file or network access."""
from calendar import Calendar
import csv
from io import StringIO
import re

from .documents import DEFAULTS, Layout, measure, settings
from .tables import cells

LIBRARY = {}
_BUILDERS = {}
PLAIN = dict(indent=0, ruling='blank')
SMALL = PLAIN | dict(cell=7, size=6.5, pitch=10)
WIDE = SMALL | dict(width=297,height=210)
CARD = SMALL | dict(width=148,height=105,left=10,right=10,top=14,bottom=9)
PASTE = '可粘贴电子表格，列间用制表符或逗号。'


def add(group, name, kind, fields, build, options=PLAIN, hint='', grids=None):
    if name in LIBRARY:
        raise ValueError(name)
    LIBRARY[name] = dict(group=group, kind=kind, hint=hint, options=options,
                         fields=[dict(label=label.lstrip('*'), area=label.startswith('*'), value=str(val))
                                 for label,val in fields])
    for index,grid in (grids or {}).items():
        LIBRARY[name]['fields'][index]['grid'] = grid
    _BUILDERS[name] = build


def expand(data):
    name = data.get('name')
    if not isinstance(name,str) or name not in LIBRARY:
        raise ValueError('请选择模板。')
    spec = LIBRARY[name]
    values = data.get('values', [f['value'] for f in spec['fields']])
    if type(values) is not list or len(values)!=len(spec['fields']):
        raise ValueError('模板字段数量有误。')
    for field,value in zip(spec['fields'],values):
        if not isinstance(value,str) or not value.strip() or len(value)>6000:
            raise ValueError('请填写'+field['label']+'（最多 6000 字符）。')
        if not field['area'] and len(value.splitlines())>1:
            raise ValueError(field['label']+'应为单行。')
    text = _BUILDERS[name](*(v.strip(' \n\r') for v in values))
    if len(text)>6000:
        raise ValueError('生成文稿超过 6000 字符，请分批填写。')
    return DEFAULTS | spec['options'] | dict(text=text)


def integer(value, low, high):
    if not re.fullmatch(r'[0-9]{1,6}',value) or not low<=int(value)<=high:
        raise ValueError(f'请填入 {low} 至 {high} 的整数。')
    return int(value)


def literal(text):
    return '\n'.join(('\\' if line.rstrip()=='---' or line.startswith(('@','|','# ','## ','\\')) else '')+line
                     for line in text.splitlines())


def fill_forms(data):
    """Replace positioned text only. Keep calibrated geometry and artwork intact."""
    source, records = data.get('text'), data.get('records')
    if not isinstance(source,str) or not isinstance(records,str) or len(source)>6000:
        raise ValueError('请先定位一页表单。')
    lines = source.splitlines()
    slots = {}
    for i,line in enumerate(lines):
        if not line.strip() or line.startswith(('@线 ','@框 ','@圆 ')):
            continue
        if not line.startswith(('@填空 ','@居中 ')) or len(line.split(maxsplit=5))!=6:
            raise ValueError('批量套写需要单页定位框。')
        slots[i] = ' '.join(line.split(maxsplit=5)[:5])
    if not slots:
        raise ValueError('先拖出一个文字框。')
    paper = data.get('paper')
    if paper is not None and type(paper) is not dict:
        raise ValueError('请检查纸张设置。')
    pages, length = [], 0
    for i,row in enumerate(rows(records,len(slots)),1):
        if i>64 or not any(row):
            raise ValueError('每批最多 64 行，每行至少填写一格。')
        for (idx,prefix),value in zip(slots.items(),row):
            lines[idx] = prefix+' '+value if value else ''
        page = '\n'.join(lines)
        length += len(page)+(5 if i>1 else 0)
        if length>6000:
            raise ValueError('生成文稿超过 6000 字符，请分批填写。')
        if paper is not None:
            try:
                Layout(settings(paper | dict(text=page))).paginate()
            except ValueError as error:
                raise ValueError(f'名单第 {i} 条：{error}') from None
        pages.append(page)
    return dict(text='\n---\n'.join(pages))


def rows(text, count=None):
    sep = '\t' if '\t' in text else ',' if ',' in text else '，'
    try:
        records = [[v.strip() for v in row] for row in csv.reader(StringIO(text),delimiter=sep,strict=True) if row]
    except csv.Error:
        raise ValueError('请检查引号或分隔符。') from None
    if not records:
        raise ValueError('请至少填写一行。')
    n = count or len(records[0])
    for i,row in enumerate(records,1):
        if len(row)!=n or any('|' in v or any(c in v for c in '\r\n') for v in row):
            raise ValueError(f'第 {i} 行应为 {n} 列，单元格内不能含换行或竖线。')
    return records


def table(records, widths=''):
    prefix = f'@列宽 {widths}\n' if widths else ''
    return prefix+'\n'.join('|'+ '|'.join(row)+'|' for row in records)


def editable(source, header, widths=''):
    """Older forms store data rows only. Full tables also carry header edits and spans."""
    if not source.startswith(('|','@列宽 ')):
        return table([header]+rows(source,len(header)),widths)
    lines = source.splitlines()
    if lines[0].startswith('@列宽 '):
        widths = lines.pop(0)[4:]
    else:
        widths = ''
    if not lines or any(not line.startswith('|') or not line.endswith('|') for line in lines):
        raise ValueError('请检查表格的行首和行尾。')
    records = [[v.strip() for v in line[1:-1].split('|')] for line in lines]
    cells(records)
    return table(records,widths)


def linked(source, header):
    block = editable(source,header)
    # Borders can span rows, but each plotted sample still has two values.
    records = [[re.sub(r'^@并[0-9]{1,4}x[0-9]{1,2}:','',v) for v in line[1:-1].split('|')]
               for line in block.splitlines() if line.startswith('|')]
    if len(records[0])!=2:
        raise ValueError('图表需要两列数据。')
    return block,records[1:]


def spreadsheet(data):
    """One parser for a dropped spreadsheet and for the inline table editor."""
    text = data.get('text')
    if not isinstance(text,str) or not 1<=len(text)<=6000:
        raise ValueError('表格需为 1 至 6000 个字符。')
    values = rows(text)
    n = len(values[0])
    if not 2<=n<=12:
        raise ValueError('表格应有 2 至 12 列。单列名单可用「姓名贴」。')
    grid = cells(values)
    if data.get('inline'):
        return dict(text=table(values))
    # Leave room for one full character plus padding in every column, then
    # share the remaining width according to the widest entry in each column.
    natural = [max(9,2+max(measure(v.text,SMALL['cell'])/(v.right-v.col) for v in col))
               for col in zip(*grid)]
    options = WIDE if sum(natural)>180 or n>=7 else SMALL
    span = options.get('width',DEFAULTS['width'])-DEFAULTS['left']-DEFAULTS['right']
    extra = span-9*n
    widths = [9+int(w*extra/sum(natural)) for w in natural]
    widths[natural.index(max(natural))] += span-sum(widths)
    return DEFAULTS | options | dict(text=table(values,' '.join(map(str,widths))))


def paragraphs(group,name,title,sections,options=None):
    fields = [('标题',title)]+[('*'+label,value) for label,value in sections]
    def build(heading,*values):
        return '\n'.join(['# '+heading]+[f'## {label}\n{literal(v)}' for (label,_),v in zip(sections,values)])
    add(group,name,'分节',fields,build,options or dict(ruling='ruled'))


def sheet(group,name,head,sample,widths='',options=SMALL):
    labels = head.split(',')
    def build(title,data):
        return '# '+title+'\n'+editable(data,labels,widths)
    add(group,name,'表格',[('标题',name),('*'+head,sample)],build,options,PASTE+' 跨页重写表头。',
        {1:dict(kind='表格',header=labels,widths=widths)})


def series(group,name,kind,title,head,data,conclusion):
    def build(caption,source,summary):
        block,records = linked(source,head.split(','))
        if any(not key or re.search(r'[:：\s]',key) for key,_ in records):
            raise ValueError('分类名不能为空，且不能含空格或冒号。')
        tokens = ' '.join(f'{key}:{val}' for key,val in records)
        return f'# {caption}\n'+block+f'\n\n@{kind} {tokens}\n## 结论\n'+literal(summary)
    add(group,name,kind,[('标题与单位',title),('*'+head,data),('*结论',conclusion)],build,SMALL,
        PASTE+' 表和图同步生成，2–12 个等距分类。',{1:dict(kind=kind,header=head.split(','))})


def lesson(title,goals,process,board,reflection):
    agenda = editable(process,['环节','师生活动','用时'],'36 108 36')
    return (f'# {title}\n## 教学目标\n{literal(goals)}\n## 教学过程\n{agenda}\n\n'
            f'## 板书设计\n@流程 {board}\n## 课后反思\n{literal(reflection)}')


add('教学','教学设计','教案',[('课题','数学教案：认识长方形'),('*教学目标','找出长方形的边和角。'),
    ('*环节，师生活动，用时','导入,观察课本封面,5 分\n探究,测量四边,20 分\n练习,画长方形,10 分'),
    ('板书步骤，用 > 分隔','观察 > 测量 > 画图'),('课后反思','补充生活中的实例。')],lesson,PLAIN | dict(pitch=14),PASTE,
    {2:dict(kind='表格',header=['环节','师生活动','用时'],widths='36 108 36'),3:dict(kind='流程')})
paragraphs('教学','听课笔记','听课：分数',[('课堂实录','用折纸表示一半。'),('评价','学生动手操作。'),('建议','增加对比练习。')])
paragraphs('教学','说课提纲','春日',[('学情','能朗读诗句。'),('重难点','理解比喻。'),('教法','分组朗读。')])
sheet('教学','课程表','节,一,二,三,四,五','1,语,数,英,语,数\n2,数,音,体,美,语','20 32 32 32 32 32')
sheet('教学','课堂观察','时间,行为,反馈','9:10,主动提问,鼓励','36 84 60')
sheet('教学','作业登记','姓名,阅读,习题,订正','小禾,完成,完成,\n小松,完成,,')
sheet('教学','单元计划','周,主题,课时,目标','1,测量,2,会用直尺','22 54 30 74')
sheet('教学','评分量规','指标,标准,分值,得分','表达,条理清晰,10,\n内容,依据充分,20,','34 90 28 28')
sheet('教学','家校沟通','日期,事项,后续','5月4日,阅读,每周交流')
paragraphs('学习','读书卡','昆虫记',[('摘录','蝉在歌唱。'),('感想','观察需要耐心。')],SMALL | dict(width=148,height=210))
paragraphs('学习','错题本','分数加法',[('原题','1/2 + 1/3'),('错因','直接相加。'),('订正','通分后得 5/6。')])
paragraphs('学习','作文提纲','家乡的桥',[('开头','河边的老桥。'),('主体','桥上的故事。'),('结尾','新的相遇。')])
sheet('学习','词汇对照','单词,释义,例句','sun,太阳,The sun is up.','40 38 102')
sheet('学习','复习安排','科目,内容,日期,完成','数学,一元方程,周三,','32 80 40 28')
sheet('学习','康奈尔笔记','提示与问题,课堂笔记','光合作用,植物利用光能\n小结,光是能量来源','54 126')
sheet('学习','阅读进度','书名,页码,日期,摘记','诗经,8,周一,关雎')


def lab(title,method,points,discussion):
    block,data = linked(points,['X','Y'])
    xy = ' '.join(f'{x},{y}' for x,y in data)
    return (f'# {title}\n## 目的与方法\n{literal(method)}\n## 表 1　测量数据\n'+block+
            f'\n## 图 1　测量曲线\n@曲线 {xy}\n## 分析与讨论\n'+literal(discussion))


add('报告','实验报告','曲线',[('标题与单位','路程测量：X 秒，Y 米'),('*目的与方法','每次记录经过的路程。'),
    ('*X，Y（按横坐标递增）','0,0\n1,2\n3,6'),('*分析与讨论','速度基本不变。')],lab,
    SMALL | dict(borders='three'),PASTE+' 横纵坐标按数值比例绘制。',{2:dict(kind='曲线',header=['X','Y'])})
series('报告','观察报告','折线','豆苗株高（厘米）','日期,株高','周一,2\n周三,4\n周五,7','五天内长高五厘米。')
series('报告','气温记录','折线','气温变化（摄氏度）','时刻,气温','清晨,-1\n正午,6\n傍晚,2','正午较暖。')
series('报告','调查统计','柱图','出行方式（人）','方式,人数','步行,8\n公交,5\n骑车,4','步行最多。')
series('报告','对照试验','柱图','材料承重（千克）','材料,承重','纸板,1.2\n木板,5.4','木板承重更大。')
paragraphs('报告','预习报告','单摆实验',[('目的与仪器','测周期。摆球，秒表。'),('原理','周期与摆长有关。'),('步骤','改变摆长并计时。')])
paragraphs('报告','实习报告','车间实习',[('任务','观察加工。'),('过程','记录工序。'),('体会','重视公差。')])
paragraphs('报告','调研纪要','阅读空间',[('对象','社区书屋'),('发现','傍晚座位紧张。'),('建议','开放阅览室。')])
sheet('报告','原始记录','组别,第一次,第二次,第三次,单位','A,1.3,1.4,1.3,毫米')
sheet('报告','仪器清单','名称,型号,量程,精度','直尺,A,30 cm,1 mm')
sheet('报告','参考资料','序号,作者,文献,年份','1,小禾,观测日记,2025','22 36 88 34')
paragraphs('办公','会议纪要','项目例会',[('参会','设计组，测试组'),('决定','周五评审。'),('行动','小禾整理问题。')])
paragraphs('办公','项目周报','第一周',[('已完成','装配底座。'),('风险','材料延迟。'),('下周','联调。')])
paragraphs('办公','复盘记录','展会复盘',[('预期','准时开场。'),('实际','延迟五分钟。'),('改进','提前布场。')])
sheet('办公','行动清单','任务,负责人,截止,进度','核对,小松,周一,完成','74 38 34 34')
sheet('办公','会议签到','序号,姓名,部门,签到','1,小禾,设计,\n2,小松,测试,','24 42 48 66')
sheet('办公','值班表','日期,早班,晚班,替班','周一,小禾,小松,')
sheet('办公','事项交接','事项,进展,接手人,备注','归档,待查,小禾,A组')
sheet('办公','联系记录','日期,对象,内容,跟进','5月1日,一组,收稿,下周')
sheet('办公','面谈提纲','问题,回答要点,备注','希望学什么,绘画,')
sheet('办公','活动议程','时间,环节,场地,主持','10:00,开场,大厅,小禾')
sheet('生产','设备巡检','点位,项目,状态,处置','A1,皮带,正常,')
sheet('生产','维修记录','设备,故障,措施,复查','笔架,松动,紧固,通过')
sheet('生产','物料清单','编码,名称,规格,数量,单位','A1,螺钉,M3,12,枚')
sheet('生产','库存盘点','货位,物品,账面,实盘,差异','B2,卡纸,30,29,-1')
sheet('生产','领用登记','物品,数量,领取人,日期','画笔,2,小禾,5月1日')
sheet('生产','借还登记','编号,物品,借用,归还','A3,卷尺,周二,')
sheet('生产','质检抽样','批号,标称,实测,判定','101,10,9.9,通过')
sheet('生产','装箱单','箱号,品名,数量,备注','01,台灯,1,轻放')
sheet('生产','制作工单','工序,材料,用量,负责人,完成','裁切,卡纸,5,小松,')
sheet('计划','一周安排','时间,一,二,三,四,五,六,日','上午,课,课,课,课,课,球,书\n下午,,,,,,,',options=WIDE)
sheet('计划','日程时间块','开始,结束,事项','08:00,09:00,阅读\n09:00,10:00,整理','40 40 100')
sheet('计划','习惯打卡','目标,一,二,三,四,五,六,日','阅读,,,,,,,\n散步,,,,,,,','40 20 20 20 20 20 20 20')
sheet('计划','旅行行程','日期,地点,交通,住宿','周六,西湖,地铁,湖畔')
sheet('计划','家庭账本','日期,用途,收入,支出,余额','5日,书,,20,80')
sheet('计划','每周菜单','日期,早餐,午餐,晚餐','周一,面包,米饭,面条')
sheet('计划','种植日志','日期,品种,浇水,生长','5日,薄荷,少量,发芽')
sheet('计划','训练记录','日期,项目,组数,时长','周一,跳绳,3,15分')


def calendar(year,month):
    y,m = integer(year,1,9999), integer(month,1,12)
    weeks = [[str(n or '') for n in week] for week in Calendar().monthdayscalendar(y,m)]
    return f'# {y} 年 {m} 月\n'+table([list('一二三四五六日')]+weeks)


add('计划','月历','日历',[('年份',2027),('月份',1)],calendar,WIDE | dict(pitch=20),'自动计算星期和闰年，周一开始。')


def checklist(name,items):
    def build(title,source):
        return '# '+title+'\n'+(editable(source,['完成','事项']) if source.startswith(('|','@列宽 ')) else
            table([['完成','事项']]+[['',v] for v in source.splitlines() if v.strip()],'24 156'))
    add('计划',name,'勾选',[('标题',name),('*每行一项',items)],build,SMALL,
        grids={1:dict(kind='表格',header=['完成','事项'],widths='24 156',checklist=True)})


checklist('待办清单','还书\n整理桌面')
checklist('出行检查','车票\n雨伞\n钥匙')
checklist('采购清单','卡纸 2 张\n笔芯 3 支')


def letters(message,source):
    data = rows(source)
    labels = data[0]
    if len(data)<2 or len(data)>65 or not all(labels) or len(set(labels))!=len(labels):
        raise ValueError('首行为不重复的字段名，另填 1–64 行数据。')
    keys = re.findall(r'{{([^{}]+)}}',message)
    if not keys or not set(keys)<=set(labels):
        raise ValueError('用 {{字段名}} 引用名单首行中的列。')
    if len(message)*len(data)+len(source)*len(keys)>100000:
        raise ValueError('批量内容过长，请分批。')
    pages = []
    for record in data[1:]:
        values = dict(zip(labels,record))
        page = literal(re.sub(r'{{([^{}]+)}}',lambda m:values[m[1]],message))
        if not page.strip():
            raise ValueError('合并结果包含空白页，请检查名单。')
        pages.append(page)
    return '\n---\n'.join(pages)


for name,message,source in [
    ('批量信件','{{姓名}}：\n欢迎加入{{小组}}。\n祝好！','姓名,小组\n小禾,美术组\n小松,科学组'),
    ('邀请函','{{姓名}}：\n诚邀您{{时间}}出席画展。','姓名,时间\n小禾,周六'),
    ('感谢卡','{{姓名}}：\n感谢您的{{帮助}}！','姓名,帮助\n小松,耐心指导'),
    ('生日卡','{{姓名}}，生日快乐！\n愿你{{祝福}}。','姓名,祝福\n小禾,天天开心'),
    ('节日贺卡','{{姓名}}：\n新年快乐！\n{{落款}}','姓名,落款\n小禾,读书会'),
    ('活动通知','{{姓名}}：\n{{地点}}集合，时间为{{时间}}。','姓名,地点,时间\n小松,操场,九点'),
    ('包裹随件卡','{{称呼}}您好！\n内附{{物品}}，请查收。','称呼,物品\n小禾,两本书'),
    ('寄语卡','给{{姓名}}\n{{寄语}}','姓名,寄语\n小松,一路顺风'),
]:
    add('信卡',name,'合并',[('*正文 · {{列名}} 处换人',message),('*首行列名，以下每人一行',source)],letters,
        dict(indent=0) if name=='批量信件' else CARD,PASTE+' 每条记录另起一页。')


def form(name,slots,w,h):
    def build(*values):
        return '\n'.join(f'@填空 {box} {text}' for (_,box,_),text in zip(slots,values))
    add('套写',name,'定位',[(label,value) for label,_,value in slots],build,
        SMALL | dict(width=w,height=h,borders='printed'), '框线仅作参考。用「定位」在底图上拖框校准。')


form('套写表单',[('科目','32 18 54 12','科学'),('班级','104 18 30 12','三班'),('课题','32 42 105 24','水的三种状态'),
              ('活动','32 78 105 48','记录冰块受热后，形态与温度的变化。')],148,210)
form('信封地址',[('邮编','9 8 55 12','000000'),('地址','26 32 128 23','春风路一号'),('收件人','53 59 94 16','小禾 收'),('寄件人','80 87 89 12','读书会 寄')],176,110)
form('明信片',[('留言','7 10 67 80','山高水长，来日再见。'),('地址','80 42 62 29','青山路三号'),('收件人','80 73 62 13','小松')],148,100)
form('报告封面',[('题目','48 74 148 34','风的测量'),('班级','84 148 89 14','三班'),('姓名','84 169 89 14','小禾'),('日期','84 190 89 14','五月三日')],210,297)
form('证书填名',[('姓名','85 68 140 20','小松'),('项目','85 97 140 20','绘画展'),('日期','184 159 78 14','五月一日')],297,210)
form('档案封面',[('编号','36 22 78 14','A-15'),('题名','45 85 144 46','活动记录'),('保管期','88 205 78 14','三年')],210,297)


def labels(source,columns,height,copies,frame):
    n,h,k = integer(columns,1,8), integer(height,10,125), integer(copies,1,64)
    if frame not in ('画框','仅定位'):
        raise ValueError('边框可填「画框」或「仅定位」。')
    items = [v.strip() for v in source.splitlines() if v.strip()]
    if len(items)*k>200:
        raise ValueError('每批最多 200 格。')
    w = 180//n
    capacity = (260//h)*n
    lines = []
    for i in range(len(items)*k):
        if i and not i%capacity:
            lines.append('---')
        x,y = 15+i%n*w,18+i%capacity//n*h
        if frame=='画框':
            lines.append(f'@框 {x} {y} {w-2} {h-2}')
        lines.append(f'@居中 {x} {y} {w-2} {h-2} '+items[i//k])
    return '\n'.join(lines)


for name,source,n,h in [
    ('姓名贴','小松\n小禾',4,18),('会议桌牌','设计组\n测试组',2,55),('图书藏书票','小禾藏书',3,36),
    ('标本标签','叶片 A01\n茎 A02',4,23),('货架位号','A-01\nA-02',5,18),('礼物吊牌','给小禾\n给小松',3,48),
    ('词汇闪卡','sun 太阳\nmoon 月亮',2,45),('园艺插牌','薄荷\n迷迭香',4,26),('展品说明','山水  水墨\n花鸟  彩铅',2,38),
    ('收纳分类','工具\n线材\n纸张',3,24),('餐桌席卡','一桌\n二桌',2,60),('样品封签','样品 01\n样品 02',3,18)
]:
    add('标签',name,'拼版',[('*每行一格',source),('每行格数',n),('行距 mm',h),('每项份数',1),('画框 / 仅定位','画框')],
        labels,SMALL,'A4 左 15、上 18 mm，格间留 2 mm。超出自动换页。')


def serial(prefix,first,count):
    start = integer(first,0,999999)
    return labels('\n'.join(prefix+str(i).zfill(len(first)) for i in range(start,start+integer(count,1,120))),
                  '4','18','1','画框')


add('标签','连续编号','序列',[('前缀','A-'),('起号（保留前导零）','001'),('张数',4)],serial,SMALL)


def paper(kind,spacing,count):
    pitch,n = integer(spacing,4,32),integer(count,1,40)
    rows = []
    if kind in ('五线谱','吉他六线谱','英语四线格'):
        size = {'五线谱':5,'吉他六线谱':6,'英语四线格':4}[kind]
        levels = [18+(i*(size+2)+j)*pitch for i in range(n) for j in range(size)]
    else:
        levels = [18+i*pitch for i in range(n+1)]
    if levels[-1]>285:
        raise ValueError('整组超出纸张，请减少行数或间距。')
    grid = kind in ('方格纸','田字格','米字格')
    width = (180//pitch)*pitch if grid else 180
    def line(x,y,u,v):
        rows.append(f'@线 {x:g},{y:g} {u:g},{v:g}')
    for i,y in enumerate(levels):
        a,b = 15,15+width
        line(b if i%2 else a,y,a if i%2 else b,y)
    if grid:
        for i in range(width//pitch+1):
            x = 15+i*pitch
            line(x,levels[0],x,levels[-1])
        if kind!='方格纸':
            for x in range(15,15+width,pitch):
                line(x+pitch/2,levels[0],x+pitch/2,levels[-1])
            for y in levels[:-1]:
                line(15,y+pitch/2,15+width,y+pitch/2)
                if kind=='米字格':
                    for x in range(15,15+width,pitch):
                        line(x,y,x+pitch,y+pitch)
                        line(x+pitch,y,x,y+pitch)
    return '\n'.join(rows)


for name,spacing,count in [('横线纸',12,8),('方格纸',10,6),('田字格',20,3),('米字格',30,2),
                           ('五线谱',4,3),('吉他六线谱',4,2),('英语四线格',4,3)]:
    add('练习纸',name,'画底纸',[('线距或格宽 mm',spacing),('行数或组数',count)],
        lambda p,n,k=name:paper(k,p,n),hint='这些线会实际绘制。普通参考线请在「纸张设置」中选择。')

for name,source,options in [
    ('方格抄写','山高水长',dict(ruling='grid',cell=12,pitch=12,size=10,indent=0)),
    ('生字练习','永\n山',dict(ruling='grid',cell=18,pitch=18,size=15,indent=0,pressure=0)),
    ('英语抄写','Good morning!',dict(ruling='ruled',cell=8,size=8,indent=0)),
    ('古诗默写','春眠不觉晓，\n处处闻啼鸟。',dict(ruling='ruled',cell=14,pitch=16,size=12,indent=2)),
    ('横线誊稿','清晨，远山渐明。',dict(ruling='ruled',pitch=10,cell=8,size=7,indent=2)),
    ('方格作文','我的家乡，山清水秀。',dict(ruling='grid',pitch=10,cell=9,size=8,indent=2))
]:
    add('学习',name,'誊写',[('*正文',source),('每行重复次数',3 if name=='生字练习' else 1)],
        lambda t,n:'\n'.join(literal(line*integer(n,1,24)) for line in t.splitlines()),options,
        '按格子或横线排版，底纸不落笔。')


def flowchart(title,steps):
    return f'# {title}\n@流程 '+ ' > '.join(steps.splitlines())


add('绘图','流程图','流程',[('标题','操作流程'),('*每行一个步骤','测量\n记录\n复核')],flowchart,grids={1:dict(kind='流程')})
add('绘图','数值曲线','曲线',[('标题','位移与时间'),('*X，Y 坐标','0,1\n1,3\n4,5')],
    lambda title,xy:f'# {title}\n@曲线 '+' '.join(','.join(row) for row in rows(xy,2)),SMALL,PASTE,{1:dict(kind='曲线')})
add('绘图','坐标折线','线段',[('*每行一个坐标 x,y','30,60\n80,20\n120,60\n30,60')],
    lambda data:'@线 '+' '.join(','.join(row) for row in rows(data,2)),hint='从纸张左上角量起，单位 mm。',grids={0:dict(kind='线')})
add('绘图','同心圆','圆',[('最小半径 mm',12),('间距 mm',8),('圈数',3)],
    lambda r,g,n:'\n'.join(f'@圆 105 140 {integer(r,1,100)+i*integer(g,1,50)}' for i in range(integer(n,1,20))))
add('绘图','尺寸样框','框',[('宽 mm',80),('高 mm',40)],
    lambda w,h:f'@框 20 20 {integer(w,1,187)} {integer(h,1,274)}')
add('绘图','直角三角形','线段',[('底 mm',80),('高 mm',60)],
    lambda a,b:f'@线 20,20 20,{20+integer(b,1,260)} {20+integer(a,1,180)},{20+int(b)} 20,20')
add('绘图','纸张对位校准','校准',[('距边 mm',12)],lambda gap:'\n'.join(
    f'@线 {x-3},{y} {x+3},{y}\n@线 {x},{y-3} {x},{y+3}'
    for d in [integer(gap,7,75)] for x in (d,210-d) for y in (d,297-d)))
