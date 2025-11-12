from setuptools import setup, find_packages

with open("requirements.txt") as f:
	install_requires = f.read().strip().split("\n")

# get version from __version__ variable in erpnext_facebook/__init__.py
from erpnext_facebook import __version__ as version

setup(
	name="erpnext_facebook",
	version=version,
	description="Facebook Lead Ads integration for ERPNext (leadgen -> Lead)",
	author="Generated",
	author_email="dev@example.com",
	packages=find_packages(),
	zip_safe=False,
	include_package_data=True,
	install_requires=install_requires
)

