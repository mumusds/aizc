"""离线设计验证原型，不是产品实现，不提供实际网络抓取/数据库事务。

校验器刻意很小，覆盖合同、边界条件与纯函数；生产代码必须另行实现并
通过真实 PostgreSQL、浏览器、网络、LLM 测试。不得将此模块作为上线服务。
"""
from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import ipaddress
import json
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, unquote, quote
from bs4 import BeautifulSoup
import idna
from markdown_it import MarkdownIt

TRACKING = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content', 'fbclid', 'gclid'}
RESERVED = {'login','settings','search','explore','topics','marketplace','collections','orgs','users','features','about','pricing','sponsors'}

def canonical_url(value: str) -> str:
    """保守URL规范化；签名/未知query不重排，不解码路径，不作网络安全保证。"""
    if not isinstance(value,str) or not value or any(ord(c)<32 for c in value):
        raise ValueError('invalid URL')
    p=urlsplit(value.strip())
    if p.scheme.lower() not in {'http','https'} or not p.hostname or p.username is not None or p.password is not None:
        raise ValueError('only credential-free HTTP(S) URLs')
    h=p.hostname.encode('idna').decode().lower().rstrip('.')
    port=p.port  # 非法端口直接ValueError
    host=f'[{h}]' if ':' in h else h
    if port is not None and (p.scheme.lower(),port) not in {('http',80),('https',443)}:
        host += f':{port}'
    # 不使用parse+reencode整条query，避免破坏签名；只移除明确跟踪参数。
    keys={unquote(x.split('=',1)[0]).lower() for x in p.query.split('&')}
    signed=bool(keys & {'sig','signature','x-amz-signature','x-goog-signature','sn'})
    query=p.query if signed else '&'.join(x for x in p.query.split('&') if unquote(x.split('=',1)[0]).lower() not in TRACKING)
    # hash路由可能标识不同网页，默认保留；仅域名特定规则允许合并锚点。
    return urlunsplit((p.scheme.lower(),host,p.path or '/',query,p.fragment))

def github_candidate(url: str) -> str | None:
    try:
        p=urlsplit(canonical_url(url))
    except ValueError:
        return None
    if p.hostname != 'github.com' or p.port not in {None,80,443}:
        return None
    parts=p.path.strip('/').split('/')
    if len(parts)<2 or parts[0].lower() in RESERVED:
        return None
    owner,repo=parts[:2]
    if repo.endswith('.git'): repo=repo[:-4]
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}',owner): return None
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',repo) or repo in {'.','..'}: return None
    return f'{owner.lower()}/{repo.lower()}'

def public_ip(value: str) -> bool:
    """仅静态地址策略示例；不替代DNS检查、重定向和连接IP绑定。"""
    try: ip=ipaddress.ip_address(value)
    except ValueError: return False
    if '%' in value: return False
    if isinstance(ip,ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip=ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not ip.is_unspecified

# 混合输入的拆分（ADR-044，向量 contracts/vectors/intent_split.json）：链接、#标签、其余文字作备注。
TAG_STOP=set(',;!?()[]{}<>"\'`，。、；：！？（）【】《》〈〉「」『』“”‘’…')  # 结束一个标签的标点
SPACE={chr(c) for c in range(0x3001) if chr(c).isspace()}|{'\ufeff'}  # 命令栏读作空白的字符（含 JavaScript 的 U+FEFF）
GAP=''.join(c for c in sorted(SPACE) if len(f'a{c}a'.splitlines())==1)  # 其中不换行的

SENTENCE_MARKS='，。；、！？（）【】「」《》“”‘’'  # 句中链接不含的标点（与服务端 links.SENTENCE_MARKS 相同）
_LINK=re.compile(r'(?i:https?)://[^\s<>"\ufeff'+SENTENCE_MARKS+r']+|\bgit@[A-Za-z0-9.-]+:[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+')
_LINK_BODY=re.compile(r'[^\s<>"\ufeff'+SENTENCE_MARKS+r']*')
# 主机里的句号“。”之后若干个标签、再接路径、查询、片段或端口时，它是标签之间的点（服务端 links.HOST_GOES_ON），否则结束链接
_HOST_ON=re.compile(r'[^/?#:@\s<>"\ufeff'+SENTENCE_MARKS+r']+(?:。[^/?#:@\s<>"\ufeff'+SENTENCE_MARKS+r']+)*(?=[/?#]|:[0-9])')
_OPENS={')':'(',']':'[','}':'{'}
_QUOTES={'(':')',"'":"'",'[':']'}  # 与服务端 links.QUOTES 相同

def _link_spans(text: str) -> list[tuple[int,int]]:
    """普通链接（scheme 不分大小写，到空白、<、>、"、中文标点为止；末尾的 .,;:!?' 与没有配对的右括号不算）与
    git@host:path 地址；主机里的“。”后面还有标签、再接路径等时算进链接。从上一条链接实际的结尾接着找。
    Markdown 链接等写法以服务端的 links.link_spans 为准，这里不覆盖。"""
    spans,at=[],0
    while (match:=_LINK.search(text,at)) is not None:
        s=match.group()
        host=s.partition('://')[2]
        if '://' in s and text[match.end():match.end()+1]=='。' and not any(c in host for c in '/?#') \
                and ':' not in host.rpartition('@')[2] and (on:=_HOST_ON.match(text,match.end()+1)):
            s=text[match.start():_LINK_BODY.match(text,on.end()).end()]
        before=text[match.start()-1] if match.start() else ''
        if before in _QUOTES:  # 链接前的括号、引号由它之后第一个不是它自己打开的那一个闭合
            depth,closing=0,_QUOTES[before]
            for k,c in enumerate(s):
                if c==before and closing!=before: depth+=1
                elif c==closing:
                    if depth==0: s=s[:k]; break
                    depth-=1
        while not s.startswith('git@'):
            t=s.rstrip(".,;:!?'")
            if t and t[-1] in _OPENS and t.count(t[-1])>t.count(_OPENS[t[-1]]): t=t[:-1]
            if t==s: break
            s=t
        spans.append((match.start(),match.start()+len(s)))
        at=match.start()+max(len(s),1)
    return spans

_SCP=re.compile(r'git@([A-Za-z0-9.-]+):((?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+?)(?:\.git)?')
_URI_SAFE="!$&'()*+,;=:@/?-._~%"

def _openable(link: str) -> str:
    """按服务端 links.openable 打开链接：git@host:path/repo(.git) 读作 https://host/path/repo；http(s) 链接的主机按
    UTS #46 非过渡映射、不是 ASCII 的标签转 punycode（faß 是 xn--fa-hia，不是 fass；解码、映射后有分隔符的，如 %2F
    解出的 /，整条原样不动），方括号里的 IPv6 字面量只转小写；路径、查询、片段里 URI 不能直接放的字符按 UTF-8 百分号
    编码（已有的转义保留，落单的 % 转义）。这里不处理用户信息（向量里没有）。"""
    found=_SCP.fullmatch(link)
    if found: return f'https://{found.group(1).lower()}/{found.group(2)}'
    p=urlsplit(link)
    if not p.hostname or p.username is not None: return link
    if p.netloc.startswith('['):  # IPv6 字面量：hostname 已转小写、去掉方括号
        try: port=p.port
        except ValueError: return link
        netloc=f'[{p.hostname}]'+(f':{port}' if port is not None else '')
    else:
        host,port_text=p.netloc.partition(':')[0],p.netloc.partition(':')[2]
        try: mapped=idna.uts46_remap(unquote(host),std3_rules=False)
        except idna.IDNAError: return link
        if any(c in ' #%/:<>?@[\\]^|\x7f' or c<' ' for c in mapped): return link  # 解出了分隔符：没有主机（links._host）
        labels=[l if l.isascii() else 'xn--'+l.encode('punycode').decode('ascii') for l in mapped.split('.')]
        netloc='.'.join(labels)+(':'+port_text if port_text else '')
    esc=lambda part: quote(re.sub(r'%(?![0-9A-Fa-f]{2})','%25',part),safe=_URI_SAFE)
    return urlunsplit((p.scheme.lower(),netloc,esc(p.path),esc(p.query),esc(p.fragment)))

# RFC 3986 的绝对 http(s) URI（服务端 links.absolute_uri 的这一部分）：主机是注册名或方括号里的 IPv6
_UNRES=r"[A-Za-z0-9._~-]"; _PCT=r"%[0-9A-Fa-f]{2}"; _SUB=r"[!$&'()*+,;=]"
_PCHAR=rf"(?:{_UNRES}|{_PCT}|{_SUB}|[:@])"
_HTTP_URI=re.compile(rf"https?://(?:(?:{_UNRES}|{_PCT}|{_SUB})*|\[[0-9A-Fa-f:.]+\])(?::[0-9]*)?(?:/{_PCHAR}*)*"
                     rf"(?:\?(?:{_PCHAR}|[/?])*)?(?:#(?:{_PCHAR}|[/?])*)?")

def _tag_spans(text: str, links: list[tuple[int,int]]) -> tuple[list[str],list[tuple[int,int]]]:
    """#标签：# 在开头，或前一个字符不是 \\w、/、&、#；到空白（SPACE）、#、TAG_STOP 或链接为止；末尾的 . 与 : 不算；
    写下的超过 80 个字符、键为空或只有数字的不是标签。同键（NFKC、去首尾空白、casefold）只算一次，至多 20 个不同的。"""
    starts={a for a,_ in links}
    inside=lambda i: any(a<=i<b for a,b in links)
    names,keys,spans=[],[],[]
    for i,c in enumerate(text):
        if c!='#' or inside(i) or (i>0 and re.match(r'[\w/&#]',text[i-1])): continue
        j=i+1
        while j<len(text) and j not in starts and text[j] not in SPACE and text[j]!='#' and text[j] not in TAG_STOP: j+=1
        while j>i+1 and text[j-1] in '.:': j-=1
        body=text[i+1:j]
        if len(body)>80: continue  # 先看写下的长度，不为更长的一段做规范化
        key=unicodedata.normalize('NFKC',body).casefold().strip()
        if not key or key.isdigit(): continue  # 规范化以后只有数字（str.isdigit：#123、#①、#❶）
        if key not in keys:
            if len(keys)==20: continue
            keys.append(key); names.append(body)
        spans.append((i,j))
    return names,spans

BREAKS=''.join(c for c in sorted(SPACE) if c not in GAP)  # 换行：str.splitlines 认的那些（\r、U+2028 等），CR LF 算一个

def _after(text: str) -> str:
    text=text.lstrip(GAP)
    return text[2:] if text.startswith('\r\n') else text[1:] if text[:1] and text[0] in BREAKS else text

def _before(text: str) -> str:
    text=text.rstrip(GAP)
    return text[:-2] if text.endswith('\r\n') else text[:-1] if text[-1:] and text[-1] in BREAKS else text

def split_note(text: str, spans: list[tuple[int,int]]) -> str:
    """去掉链接与标签，其余照写下的样子；只有开头（结尾）的若干个连同其后（其前）的空白与一个换行一起去掉。"""
    if not spans: return text
    kept,at=[],0
    for a,b in sorted(spans):
        kept.append(text[at:a]); at=b
    kept.append(text[at:])
    written=[k for k,part in enumerate(kept) if part.strip(''.join(SPACE))]  # 空白按 SPACE 判断（含 U+FEFF）
    if not written: return ''
    i,j=written[0],written[-1]  # 先定下首尾有字的片段，再裁剪
    if i>0: kept[i]=_after(kept[i])
    if j<len(kept)-1: kept[j]=_before(kept[j])
    return ''.join(kept[i:j+1])

def parse_intent(text: str) -> dict:
    # 只识别显式#标签；自然语言推断需生产LLM和独立评测，不能编造推断准确率。
    links=_link_spans(text)
    tags,tag_spans=_tag_spans(text,links)
    urls=[]
    for a,b in links:
        try: url=canonical_url(_openable(text[a:b]))
        except ValueError: continue
        if _HTTP_URI.fullmatch(url): urls.append(url)
    urls=list(dict.fromkeys(urls))
    return {'raw_input':text,'explicit_tags':tags,'suggested_tags':[],
            'user_note':split_note(text,links+tag_spans),'resource_urls':urls,'scope':'single' if len(urls)<=1 else 'batch',
            'needs_confirmation':len(urls)>20,
            # 2.0：命令与类型提示由命令栏的确定性解析填写（validation/reference_v2.py），这里没有命令时为空。
            'command':None,'type_hint':None,'subtype':None,'output_locale':'zh-CN'}

def markdown_links(text: str) -> list[str]:
    urls=[]
    for token in MarkdownIt().parse(text):
        for child in token.children or []:
            if child.type=='link_open': urls.append(child.attrGet('href'))
    return list(dict.fromkeys(urls))

def clean_fixture_html(html: str) -> dict:
    """针对受控fixture的规则清洗，不是通用网页/公众号适配器。"""
    soup=BeautifulSoup(html,'html.parser')
    body=soup.find('article') or soup
    for tag in list(body.select('script,style,nav,footer,form,iframe,[data-ad="true"],.advertisement')):
        tag.decompose()
    code=[p.get_text() for p in body.find_all('pre')]
    links=[a.get('href') for a in body.find_all('a',href=True)]
    images=[x.get('src') for x in body.find_all('img')]
    return {'text':body.get_text('\n',strip=True),'code':code,'links':links,'images':images}

def block_hash(block: dict) -> str:
    # 仅hash语义载荷；id/origin可因版本变化，不进入载荷hash。
    payload={k:block[k] for k in ('type','text','attrs')}
    return sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

FROZEN_TYPES={'code','math','table'}

def frozen_payload(block: dict) -> tuple:
    """冻结块受保护的部分：类型、文字与除 language 以外的属性。language 只能经 set_code_language 改变，不算改动内容（ADR-011）。"""
    attrs={k:v for k,v in block['attrs'].items() if not (block['type']=='code' and k=='language')}
    return (block['type'],block['text'],json.dumps(attrs,ensure_ascii=False,sort_keys=True,separators=(',',':')))

def frozen_hash(block: dict) -> str:
    return sha256(json.dumps(frozen_payload(block),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def flatten_blocks(blocks: list[dict], max_depth: int=32, max_blocks: int=20000) -> list[dict]:
    """有界前序遍历；捕获嵌套技术块、超深结构与非法循环。"""
    output=[]; stack=[(b,0,frozenset()) for b in reversed(blocks)]
    while stack:
        b,depth,ancestors=stack.pop()
        if depth>max_depth or len(output)>=max_blocks: raise ValueError('AST_LIMIT_EXCEEDED')
        if id(b) in ancestors: raise ValueError('AST_CYCLE')
        if not isinstance(b,dict) or not isinstance(b.get('children',[]),list): raise ValueError('INVALID_BLOCK')
        output.append(b)
        next_ancestors=ancestors|{id(b)}
        stack.extend((c,depth+1,next_ancestors) for c in reversed(b.get('children',[])))
    return output

def validate_preservation(before: list[dict], after: list[dict]) -> bool:
    a_blocks=flatten_blocks(before);z_blocks=flatten_blocks(after)
    a=[frozen_hash(b) for b in a_blocks if b['type'] in FROZEN_TYPES]
    z=[frozen_hash(b) for b in z_blocks if b['type'] in FROZEN_TYPES]
    if a!=z: return False
    # 容器text只保存自身文字，不复制children内容；这是Canonical AST约定。
    compact=lambda bs: re.sub(r'\s+','', ''.join(b['text'] for b in bs))
    return compact(a_blocks)==compact(z_blocks)

def rrf(rankings: list[list[str]], k: int=60) -> list[tuple[str,float]]:
    if k<1: raise ValueError('k must be positive')
    scores=defaultdict(float)
    for ranking in rankings:
        seen=set()
        for rank,docid in enumerate(ranking,1):
            if docid in seen: continue
            seen.add(docid);scores[docid]+=1/(k+rank)
    return sorted(scores.items(),key=lambda item:(-item[1],item[0]))

def sort_stars(items: list[dict]) -> list[dict]:
    if any(x['stars'] is not None and (type(x['stars']) is not int or x['stars']<0) for x in items):
        raise ValueError('non-negative integer stars or null required')
    return sorted(items,key=lambda x:(x['stars'] is None,-(x['stars'] or 0),x['id']))

def visible_context(rows: list[dict],workspace: str,states=('saved',)) -> list[dict]:
    # 权限过滤必须在上下文组装/LLM调用之前；数据库RLS仍需独立真实测试。
    return [r for r in rows if r['workspace_id']==workspace and r['library_state'] in states and r['library_state']!='deleted']

def valid_quote(blocks: dict[str,str],block_id: str,quote: str) -> bool:
    return bool(quote) and block_id in blocks and quote in blocks[block_id]

def compatible_vectors(a: dict,b: dict) -> bool:
    return a['profile_id']==b['profile_id'] and a['dimension']==b['dimension'] and len(a['vector'])==a['dimension'] and len(b['vector'])==b['dimension']

def csv_safe(value: str) -> str:
    return "'"+value if value.lstrip().startswith(('=','+','-','@','\t','\r')) else value

class IdempotencyStore:
    """进程内语义原型，无持久性、并发锁、事务，严禁生产使用。"""
    def __init__(self): self.records={}
    def accept(self,workspace: str,key: str,payload: dict) -> tuple[str,bool]:
        digest=sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        pair=(workspace,key)
        if pair in self.records:
            old,receipt=self.records[pair]
            if old!=digest: raise ValueError('IDEMPOTENCY_CONFLICT')
            return receipt,False
        receipt=sha256((workspace+key).encode()).hexdigest()[:32]
        self.records[pair]=(digest,receipt)
        return receipt,True

@dataclass
class Lease:
    token: str
    expires_at: int
    def acquire(self,new_token: str,now: int,ttl: int=90):
        if now<self.expires_at: raise ValueError('LEASE_BUSY')
        self.token,self.expires_at=new_token,now+ttl
    def can_commit(self,token: str,now: int) -> bool:
        return token==self.token and now<self.expires_at
