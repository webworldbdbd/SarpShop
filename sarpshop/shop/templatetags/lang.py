from django import template
register = template.Library()

@register.simple_tag(takes_context=True)
def t(context, bn, en):
    request = context.get("request")
    return en if request and request.session.get("lang") == "en" else bn
