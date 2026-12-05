"""The only dispatch point: trusted filesystem include or isolated user definition."""
from django import template
from django.template.loader import get_template
from cms.services.block_templates import get_definition, validate_values
from cms.services.user_block_renderer import project, render_user

register = template.Library()


@register.simple_tag(takes_context=True)
def cms_render_block(context, block, page, lang):
    if block.template.startswith("user:"):
        definition = get_definition(block.template)
        values = project(block, page, lang)
        validate_values(definition.field_schema, values, localized=True)
        return render_user(definition, values, f"cms-block-{block.pk}")
    with context.push(block=block, data=block.data, page=page, lang=lang):
        return get_template("website/blocks/" + block.template).template.render(context)
