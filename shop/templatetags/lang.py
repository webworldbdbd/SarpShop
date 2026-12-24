from django import template
register = template.Library()

@register.simple_tag(takes_context=True)
def t(context, bn, en):
    request = context.get("request")
    return en if request and request.session.get("lang") == "en" else bn


@register.simple_tag(takes_context=True)
def status(context, code):
    from shop.models import STATUS_TEXT
    request = context.get("request")
    bn, en = STATUS_TEXT.get(code, (code, code))
    return en if request and request.session.get("lang") == "en" else bn

@register.simple_tag(takes_context=True)
def pname(context, product):
    request = context.get("request")
    english = request and request.session.get("lang") == "en"
    return product.name_en if english and product.name_en else product.name
