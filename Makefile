.PHONY: lint validate test all

TEMPLATES := mgn-management-account.yaml mgn-member-account.yaml mgn-operations-account.yaml

lint:
	cfn-lint $(TEMPLATES)

validate: $(TEMPLATES)
	@for tpl in $(TEMPLATES); do \
		echo "Validating $$tpl..."; \
		aws cloudformation validate-template --template-body file://$$tpl > /dev/null && echo "  ✓ $$tpl"; \
	done

test:
	python -m pytest tests/ -v

check-lambda-drift:
	@echo "Checking inline Lambda code parity with lambda/mgn_organization_setup.py..."
	@python -c "\
	import yaml, textwrap, sys; \
	tpl = yaml.safe_load(open('mgn-management-account.yaml')); \
	inline = tpl['Resources']['MGNOrganizationSetupFunction']['Properties']['Code']['ZipFile']; \
	standalone = open('lambda/mgn_organization_setup.py').read(); \
	if inline.strip() != standalone.strip(): \
	    print('ERROR: Inline Lambda code has drifted from lambda/mgn_organization_setup.py'); \
	    sys.exit(1); \
	else: \
	    print('  ✓ Inline and standalone Lambda code are in sync')"

all: lint test check-lambda-drift
