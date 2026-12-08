import copy,json
from pathlib import Path
import pytest
from jsonschema import Draft202012Validator,FormatChecker
from validation.reference import *
R=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('original,want',[
 ('HTTPS://Example.COM:443/x?utm_source=a&v=1#part','https://example.com/x?v=1#part'),
 ('http://example.com:80','http://example.com/'),
 ('https://example.com/doc?sig=A%2BB&x=2&x=1','https://example.com/doc?sig=A%2BB&x=2&x=1'),
 ('https://example.com/a%2Fb','https://example.com/a%2Fb'),
 ('https://例子.测试/a','https://xn--fsqu00a.xn--0zwm56d/a'),
 ('https://example.com:8443/x','https://example.com:8443/x'),
])
def test_canonical(original,want):assert canonical_url(original)==want

@pytest.mark.parametrize('url',['file:///etc/passwd','javascript:alert(1)','https://user:pass@example.com/','https://example.com:wrong/','https://example.com/\nsecret','//example.com/a',''])
def test_bad_urls(url):
    with pytest.raises(ValueError):canonical_url(url)

@pytest.mark.parametrize('url,want',[
 ('https://github.com/OWNER/Repo.git','owner/repo'),
 ('https://github.com/a/b/tree/main/src','a/b'),
 ('https://github.com/a/b/issues/1','a/b'),
 ('https://github.com/a/b#install','a/b'),
 ('https://github.com/login/oauth',None),
 ('https://github.com.evil.test/a/b',None),
 ('https://github.com/a',None),
 ('https://github.com/a/%2e%2e',None),
 ('https://github.com/a/..',None),
 ('https://github.com:8443/a/b',None),
 ('https://github.com@evil.test/a/b',None),
])
def test_github_candidates(url,want):assert github_candidate(url)==want

@pytest.mark.parametrize('address',['127.0.0.1','10.0.0.1','172.16.0.1','192.168.1.1','169.254.169.254','0.0.0.0','::1','fc00::1','fe80::1','::ffff:127.0.0.1','224.0.0.1','0177.0.0.1','2130706433','fe80::1%eth0','localhost'])
def test_private_ip_denied(address):assert not public_ip(address)

@pytest.mark.parametrize('address',['8.8.8.8','1.1.1.1','2606:4700:4700::1111'])
def test_public_address(address):assert public_ip(address)

def test_intent_explicit_and_raw_preserved():
    text='#记忆 #Rust 以后研究它的上下文；别覆盖这句话 https://github.com/example/agent'
    intent=parse_intent(text)
    assert intent['raw_input']==text
    assert intent['explicit_tags']==['记忆','Rust']
    assert intent['user_note']=='以后研究它的上下文；别覆盖这句话'  # 链接与 #标签之外的文字（ADR-044）
    assert intent['resource_urls']==['https://github.com/example/agent']
    schema=json.loads((R/'contracts/intent.schema.json').read_text())
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(intent)

INTENT_SPLIT=json.loads((R/'contracts/vectors/intent_split.json').read_text(encoding='utf-8'))['cases']

@pytest.mark.parametrize('case',INTENT_SPLIT,ids=[c['input'][:30] for c in INTENT_SPLIT])
def test_intent_split_vectors(case):
    # ADR-044：链接、#标签、其余文字作备注；输出仍符合 intent.schema.json
    intent=parse_intent(case['input'])
    assert intent['explicit_tags']==case['explicit_tags']
    assert intent['user_note']==case['user_note']
    assert intent['resource_urls']==case['resource_urls']
    schema=json.loads((R/'contracts/intent.schema.json').read_text())
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(intent)

def test_duplicate_input_does_not_duplicate_url():
    got=parse_intent('#AI #AI https://github.com/a/b https://github.com/a/b')
    assert got['explicit_tags']==['AI'] and len(got['resource_urls'])==1

def test_article_fixture_code_and_images():
    clean=clean_fixture_html((R/'fixtures/dirty_article.html').read_text())
    assert '购买推广课' not in clean['text'] and '不得执行' not in clean['text']
    assert clean['code']==['def save(x):\n    return x < 3 and x != 0\n']
    assert clean['images']==['architecture.png']
    assert github_candidate(clean['links'][0])=='example/memory'

def test_markdown_code_is_not_discovery():
    urls=markdown_links((R/'fixtures/links.md').read_text())
    assert urls==['https://github.com/example/memory','https://github.com/example/search']

def blocks():
    return [{'type':'paragraph','text':'原作者观点保持。','attrs':{}},
            {'type':'code','text':'print(1)\n','attrs':{'raw_code':'print(1)\n'}},
            {'type':'math','text':'x <= 5','attrs':{}},
            {'type':'table','text':'speed|3.2','attrs':{'cells':[['speed','3.2']]}}]

def test_content_whitespace_allowed():
    a=blocks();z=copy.deepcopy(a);z[0]['text']='原作者\n观点保持。'
    assert validate_preservation(a,z)

@pytest.mark.parametrize('index',[0,1,2,3])
def test_content_mutation_refused(index):
    a=blocks();z=copy.deepcopy(a);z[index]['text']+='新的事实'
    assert not validate_preservation(a,z)

def test_code_indentation_protected():
    a=blocks();z=copy.deepcopy(a);z[1]['attrs']['raw_code']='  print(1)\n'
    assert not validate_preservation(a,z)

def test_hash_deterministic():
    b=blocks()[0];assert block_hash(b)==block_hash(dict(reversed(list(b.items()))))

def test_code_language_annotation_is_not_a_content_change():
    # set_code_language 是唯一允许模型做的代码块改动，改语言标注不能让版本作废（ADR-011）
    a=blocks();a[1]['attrs']['language']=None
    z=copy.deepcopy(a);z[1]['attrs']['language']='python'
    assert validate_preservation(a,z) and frozen_hash(a[1])==frozen_hash(z[1])
    z[1]['attrs']['raw_code']='print(2)\n'
    assert not validate_preservation(a,z)

def test_language_is_protected_outside_code_blocks():
    a=blocks();a[3]['attrs']['language']='zh'
    z=copy.deepcopy(a);z[3]['attrs']['language']='en'
    assert not validate_preservation(a,z)

def test_star_integer_sort_null_last_and_stable():
    xs=[{'id':'c','stars':None},{'id':'b','stars':10001},{'id':'a','stars':10001},{'id':'d','stars':9999},{'id':'e','stars':0}]
    assert [x['id'] for x in sort_stars(xs)]==['a','b','d','e','c']

@pytest.mark.parametrize('bad',[-1,'10k',1.2,True])
def test_bad_star_values(bad):
    with pytest.raises(ValueError):sort_stars([{'id':'x','stars':bad}])

def test_rrf_multi_retriever():
    scores=rrf([['a','b'],['b','c']]);assert scores[0][0]=='b'
    assert rrf([['b'],['a']])[0][0]=='a'

def test_rrf_duplicate_document_not_double_counted():
    assert dict(rrf([['a','a']]))['a']==1/61

def test_context_permissions_before_llm():
    rows=[{'id':'ok','workspace_id':'mine','library_state':'saved'},
          {'id':'secret','workspace_id':'other','library_state':'saved'},
          {'id':'gone','workspace_id':'mine','library_state':'deleted'},
          {'id':'suggest','workspace_id':'mine','library_state':'discovered'}]
    assert [x['id'] for x in visible_context(rows,'mine')]==['ok']

@pytest.mark.parametrize('bid,quote,want',[('b1','作者原文',True),('b1','AI编造的',False),('b2','作者原文',False),('b1','',False)])
def test_citations(bid,quote,want):assert valid_quote({'b1':'这里是作者原文。'},bid,quote)==want

def test_embedding_profiles_must_match_even_same_dimension():
    a={'profile_id':'a','dimension':3,'vector':[1,2,3]};b={**a,'profile_id':'b'}
    assert compatible_vectors(a,a) and not compatible_vectors(a,b)
    assert not compatible_vectors(a,{**a,'vector':[1,2]})

def test_idempotency_same_reordered_payload():
    s=IdempotencyStore();first,new=s.accept('w','key',{'a':1,'b':2})
    second,new2=s.accept('w','key',{'b':2,'a':1});assert first==second and new and not new2

def test_idempotency_conflict():
    s=IdempotencyStore();s.accept('w','key',{'a':1})
    with pytest.raises(ValueError,match='CONFLICT'):s.accept('w','key',{'a':2})

def test_idempotency_workspace_isolation():
    s=IdempotencyStore();a,_=s.accept('a','key',{'v':1});b,_=s.accept('b','key',{'v':1});assert a!=b

def test_stale_lease_cannot_commit():
    l=Lease('old',90);assert l.can_commit('old',89) and not l.can_commit('old',90)
    l.acquire('new',91)
    assert not l.can_commit('old',92) and l.can_commit('new',92)
    with pytest.raises(ValueError,match='BUSY'):l.acquire('third',93)

@pytest.mark.parametrize('text',['=SUM(A1:A2)','+cmd','-1+2','@IMPORT','  =danger'])
def test_csv_injection_escape(text):assert csv_safe(text).startswith("'")

def test_csv_plain_text_preserved():assert csv_safe('普通标题')=='普通标题'


# 第二轮补充的对抗样本：嵌套技术块也必须保真。
def test_nested_code_preservation():
    a=[{'type':'list','text':'例子','attrs':{},'children':[{'type':'code','text':'x = 1','attrs':{'raw_code':'x = 1'},'children':[]}]}]
    b=copy.deepcopy(a);b[0]['children'][0]['attrs']['raw_code']='x = 2'
    assert not validate_preservation(a,b)

def test_nested_paragraph_text_preservation():
    a=[{'type':'list','text':'','attrs':{},'children':[{'type':'paragraph','text':'事实A','attrs':{},'children':[]}]}]
    b=copy.deepcopy(a);b[0]['children'][0]['text']='虚构B'
    assert not validate_preservation(a,b)

def test_reference_cycle_is_rejected():
    a={'type':'list','text':'','attrs':{},'children':[]};a['children'].append(a)
    with pytest.raises(ValueError):validate_preservation([a],[a])


def test_tree_depth_limit():
    root={'type':'list','text':'','attrs':{},'children':[]};node=root
    for _ in range(34):
        child={'type':'list','text':'','attrs':{},'children':[]};node['children']=[child];node=child
    with pytest.raises(ValueError,match='LIMIT'):flatten_blocks([root])

def test_tree_count_limit():
    block={'type':'paragraph','text':'x','attrs':{}}
    with pytest.raises(ValueError,match='LIMIT'):flatten_blocks([block]*4,max_blocks=3)


def test_signature_query_preserves_tracking_parameter():
    url='https://example.com/a?utm_source=x&sig=A%2BB&x=1'
    assert canonical_url(url)==url

def test_hash_routes_not_merged():
    assert canonical_url('https://example.com/#/a')!=canonical_url('https://example.com/#/b')
