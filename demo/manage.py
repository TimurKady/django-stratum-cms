#!/usr/bin/env python
"""Run the standalone CMS demonstration project."""
import os
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "fieldnotes.settings")
from django.core.management import execute_from_command_line
execute_from_command_line(sys.argv)
