import difflib
import re

from django.db.models import F, Q

from .models import SearchMiss, SearchWord


def _synonyms():
    forward, backward = {}, {}
    for w in SearchWord.objects.all():
        terms = [m.strip() for m in w.meaning.split(",") if m.strip()]
        forward[w.word] = terms
        for term in terms:
            backward.setdefault(term.lower(), set()).update(terms)
    return forward, backward


def _match(terms):
    cond = Q()
    for t in terms:
        cond |= (Q(name__icontains=t) | Q(name_en__icontains=t) | Q(short_description__icontains=t)
                 | Q(category__name__icontains=t) | Q(brand__name__icontains=t) | Q(sku__iexact=t))
    return cond


def search(qs, text):
    """Finds products even when the customer types Bengali words in English letters or misspells them."""
    tokens = [t for t in re.split(r"[\s,]+", (text or "").lower().strip()) if t]
    if not tokens:
        return qs
    synonyms, backward = _synonyms()
    groups = []
    for token in tokens:
        key = token if token in synonyms else None
        if not key and len(token) >= 4 and token.isascii():
            close = difflib.get_close_matches(token, list(synonyms), n=1, cutoff=0.8)
            key = close[0] if close else None
        groups.append({token, *synonyms.get(key, []), *backward.get(token, [])})
    strict = qs
    for group in groups:
        strict = strict.filter(_match(group))
    if strict.exists():
        return strict
    return qs.filter(_match(set().union(*groups)))


def log_miss(text):
    """Remembers what customers looked for and did not find."""
    query = " ".join((text or "").lower().split())[:100]
    if len(query) < 2:
        return
    if SearchMiss.objects.filter(query=query).update(count=F("count") + 1):
        return
    if SearchMiss.objects.count() < 2000:
        SearchMiss.objects.get_or_create(query=query)
