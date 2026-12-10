"""Generate crawlable pages only from the validated public catalogues."""
import html
import json
import re
import urllib.parse
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

TOPICS = {
    "short-s01": ["How to write better AI prompts","Weak versus strong ChatGPT prompts","Prompt engineering for beginners"],
    "short-s02": ["Professional email writing with AI","Rewrite a business email","AI email prompts"],
    "short-s03": ["50 percent wage rule India","Salary structure and wage components","Understanding wage rules"],
    "short-s04": ["Salary calculation based on attendance in Excel","Monthly payroll formula","Attendance based salary calculation"],
    "short-s05": ["PF calculation in Excel","Provident fund calculation worksheet","Payroll Excel practice"],
    "short-s06": ["Question paper blueprint for teachers","Exam paper planning with AI","Assessment blueprint"],
    "short-s07": ["Remedial teaching plan with AI","Learning support for struggling students","Teacher planning prompts"],
    "short-s08": ["How to verify AI generated answers","AI fact checking","Check ChatGPT responses"],
    "short-s09": ["Difference between CGST SGST and IGST","GST basics India","Intra state and inter state GST"],
    "short-s10": ["Convert numbers to words in Excel","Amount in words Excel","Excel number conversion"],
    "short-s11": ["GST rate dropdown in Excel","Excel data validation for GST","GST spreadsheet practice"],
    "short-s12": ["Summarise YouTube videos using Gemini","AI video summaries","Google Gemini tutorial"],
    "short-s13": ["Free AI tools on mobile phones","AI assistant on smartphone","Mobile AI for beginners"],
    "short-s14": ["Write promotional offer messages with AI","Business marketing message prompts","Sales offer copy"],
    "short-s15": ["Excel stock register with reorder alert","Inventory management spreadsheet","Reorder level tracking"],
    "short-s16": ["Write poster content with AI","Promotional poster copy","AI marketing prompts"],
    "short-s17": ["ChatGPT free plan usage limits","Is ChatGPT free unlimited","Understanding AI usage limits"],
    "short-s18": ["Identify fake ChatGPT Plus offers","AI subscription scam warning signs","Online safety"],
    "short-s19": ["Manage free AI usage limits","Use AI free plans efficiently","AI productivity tips"],
    "short-s20": ["XLOOKUP versus VLOOKUP in Excel","Excel lookup functions practice","Learn XLOOKUP"],
    "short-s21": ["Fix Excel NA lookup errors","Troubleshoot Excel formulas","Excel lookup error practice"],
    "short-s22": ["Lookup values to the left in Excel","Left lookup formula","Excel lookup techniques"],
    "short-s23": ["Convert PDF to podcast with NotebookLM","NotebookLM audio overview","AI audio summaries"],
    "short-s24": ["Create mind maps from notes with AI","NotebookLM mind map","Visual study notes"],
    "short-s25": ["AI answers with source citations","Verify AI sources","Source grounded AI research"],
}
def esc(x):
    return html.escape(str(x), quote=True)
def publish(output, base, videos, independent):
    output=Path(output)
    template=(output/'index.html').read_text(encoding='utf-8')
    entries=[]
    for v in videos+independent:
        route=('v/'+v['id']+'/') if not v.get('kind') else v['page_url'][len(base):]
        url=base+route
        title=v['title']
        desc=v.get('description') or ('Free learning resources for '+title+'.')
        topics=TOPICS.get(v['id'], [title, v.get('category','Practical learning resources')])
        topics=list(dict.fromkeys(topics))
        image=v.get('cover_url','')
        if not v.get('kind') and v.get('youtube_url'):
            image='https://i.ytimg.com/vi/'+v['youtube_url'].split('v=')[-1]+'/hqdefault.jpg'
        entries.append((v,url,route,title,desc,topics,image))
    def head(page,title,desc,url,image='',schema=None):
        page=re.sub(r'<title>.*?</title>', '<title>'+esc(title)+'</title>',page,count=1,flags=re.S)
        page=re.sub(r'<meta name="description"[^>]*>', '<meta name="description" content="'+esc(desc[:220])+'">',page,count=1)
        meta='<link rel="canonical" href="'+esc(url)+'"><meta property="og:type" content="website"><meta property="og:site_name" content="Digital Pathshala"><meta property="og:title" content="'+esc(title)+'"><meta property="og:description" content="'+esc(desc[:220])+'"><meta property="og:url" content="'+esc(url)+'"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="'+esc(title)+'"><meta name="twitter:description" content="'+esc(desc[:220])+'">'
        if image:
            meta+='<meta property="og:image" content="'+esc(image)+'"><meta name="twitter:image" content="'+esc(image)+'">'
        if schema:
            meta+='<script type="application/ld+json">'+json.dumps(schema,ensure_ascii=False).replace('<','\\u003c')+'</script>'
        return page.replace('</head>',meta+'</head>',1)
    for v,url,route,title,desc,topics,image in entries:
        page=template.replace('<head>','<head><base href="'+esc(base)+'">',1)
        schema={'@context':'https://schema.org','@type':'LearningResource','name':title,'description':desc,'url':url,'isAccessibleForFree':True,'inLanguage':'en','publisher':{'@type':'Organization','name':'Digital Pathshala by Aaryaman Goenka'}}
        page=head(page,title+' | Free Resource | Digital Pathshala',desc,url,image,schema)
        related=[x for x in entries if x[0]['id']!=v['id']]
        words=set(re.findall(r'\w+', ' '.join(topics).lower()))
        related.sort(key=lambda x:len(words & set(re.findall(r'\w+', ' '.join(x[5]).lower()))),reverse=True)
        content='<section class="section container"><h1>'+esc(title)+'</h1><p>'+esc(desc)+'</p><h2>Topics covered</h2><ul>'+''.join('<li>'+esc(t)+'</li>' for t in topics)+'</ul><p>Free companion learning material from Digital Pathshala.</p></section>'
        page=re.sub(r'<main id="app">.*?</main>',lambda m:'<main id="app">'+content+'</main>',page,count=1,flags=re.S)
        extra='<section class="section container"><h2>Related learning topics</h2><div class="tags">'+''.join('<span class="tag">'+esc(t)+'</span>' for t in topics)+'</div><h2>Explore more free resources</h2><ul>'+''.join('<li><a href="'+esc(x[1])+'">'+esc(x[3])+'</a></li>' for x in related[:5])+'</ul></section>'
        page=page.replace('</main>','</main>'+extra,1)
        target=output/route/'index.html';target.parent.mkdir(parents=True,exist_ok=True);target.write_text(page,encoding='utf-8')
    home=head(template,'Free AI, Excel and Digital Skills Resources | Digital Pathshala','Free e-books, Excel templates, AI learning guides and companion resources from Digital Pathshala by Aaryaman Goenka.',base)
    links='<section class="section container"><h1>Free learning resources</h1><ul>'+''.join('<li><a href="'+esc(x[1])+'">'+esc(x[3])+'</a></li>' for x in entries)+'</ul></section>'
    home=re.sub(r'<main id="app">.*?</main>',lambda m:'<main id="app">'+links+'</main>',home,count=1,flags=re.S)
    (output/'index.html').write_text(home,encoding='utf-8')
    root=Element('urlset',xmlns='http://www.sitemaps.org/schemas/sitemap/0.9')
    for url in [base]+[x[1] for x in entries]:
        SubElement(SubElement(root,'url'),'loc').text=url
    (output/'sitemap.xml').write_bytes(tostring(root,encoding='utf-8',xml_declaration=True))
    (output/'robots.txt').write_text('User-agent: *\nAllow: /\nSitemap: '+base+'sitemap.xml\n',encoding='utf-8')
