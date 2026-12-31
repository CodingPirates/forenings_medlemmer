from django.core.management.base import BaseCommand
from members.models import Municipality

# Source: api.dataforsyningen.dk/kommuner — stable since the 2007 municipal reform
_MUNICIPALITY_REGIONS = {
    "0101": "Region Østdanmark",
    "0147": "Region Østdanmark",
    "0151": "Region Østdanmark",
    "0153": "Region Østdanmark",
    "0155": "Region Østdanmark",
    "0157": "Region Østdanmark",
    "0159": "Region Østdanmark",
    "0161": "Region Østdanmark",
    "0163": "Region Østdanmark",
    "0165": "Region Østdanmark",
    "0167": "Region Østdanmark",
    "0169": "Region Østdanmark",
    "0173": "Region Østdanmark",
    "0175": "Region Østdanmark",
    "0183": "Region Østdanmark",
    "0185": "Region Østdanmark",
    "0187": "Region Østdanmark",
    "0190": "Region Østdanmark",
    "0201": "Region Østdanmark",
    "0210": "Region Østdanmark",
    "0217": "Region Østdanmark",
    "0219": "Region Østdanmark",
    "0223": "Region Østdanmark",
    "0230": "Region Østdanmark",
    "0240": "Region Østdanmark",
    "0250": "Region Østdanmark",
    "0260": "Region Østdanmark",
    "0270": "Region Østdanmark",
    "0400": "Region Østdanmark",
    "0411": "Region Østdanmark",
    "0253": "Region Østdanmark",
    "0259": "Region Østdanmark",
    "0265": "Region Østdanmark",
    "0269": "Region Østdanmark",
    "0306": "Region Østdanmark",
    "0316": "Region Østdanmark",
    "0320": "Region Østdanmark",
    "0326": "Region Østdanmark",
    "0329": "Region Østdanmark",
    "0330": "Region Østdanmark",
    "0336": "Region Østdanmark",
    "0340": "Region Østdanmark",
    "0350": "Region Østdanmark",
    "0360": "Region Østdanmark",
    "0370": "Region Østdanmark",
    "0376": "Region Østdanmark",
    "0390": "Region Østdanmark",
    "0410": "Region Syddanmark",
    "0420": "Region Syddanmark",
    "0430": "Region Syddanmark",
    "0440": "Region Syddanmark",
    "0450": "Region Syddanmark",
    "0461": "Region Syddanmark",
    "0479": "Region Syddanmark",
    "0480": "Region Syddanmark",
    "0482": "Region Syddanmark",
    "0492": "Region Syddanmark",
    "0510": "Region Syddanmark",
    "0530": "Region Syddanmark",
    "0540": "Region Syddanmark",
    "0550": "Region Syddanmark",
    "0561": "Region Syddanmark",
    "0563": "Region Syddanmark",
    "0573": "Region Syddanmark",
    "0575": "Region Syddanmark",
    "0580": "Region Syddanmark",
    "0607": "Region Syddanmark",
    "0621": "Region Syddanmark",
    "0630": "Region Syddanmark",
    "0615": "Region Midtjylland",
    "0657": "Region Midtjylland",
    "0661": "Region Midtjylland",
    "0665": "Region Midtjylland",
    "0671": "Region Midtjylland",
    "0706": "Region Midtjylland",
    "0707": "Region Midtjylland",
    "0710": "Region Midtjylland",
    "0727": "Region Midtjylland",
    "0730": "Region Midtjylland",
    "0740": "Region Midtjylland",
    "0741": "Region Midtjylland",
    "0746": "Region Midtjylland",
    "0751": "Region Midtjylland",
    "0756": "Region Midtjylland",
    "0760": "Region Midtjylland",
    "0766": "Region Midtjylland",
    "0779": "Region Midtjylland",
    "0791": "Region Midtjylland",
    "0773": "Region Nordjylland",
    "0787": "Region Nordjylland",
    "0810": "Region Nordjylland",
    "0813": "Region Nordjylland",
    "0820": "Region Nordjylland",
    "0825": "Region Nordjylland",
    "0840": "Region Nordjylland",
    "0846": "Region Nordjylland",
    "0849": "Region Nordjylland",
    "0851": "Region Nordjylland",
    "0860": "Region Nordjylland",
}


class Command(BaseCommand):
    help = "Populate the region field on all Municipality records"

    def handle(self, *args, **options):
        updated = 0
        skipped = 0

        for municipality in Municipality.objects.all():
            region = _MUNICIPALITY_REGIONS.get(municipality.dawa_id)
            if region:
                municipality.region = region
                municipality.save(update_fields=["region"])
                updated += 1
            else:
                self.stdout.write(
                    self.style.WARNING(
                        f"No region found for {municipality.name} (dawa_id={municipality.dawa_id})"
                    )
                )
                skipped += 1

        self.stdout.write(
            self.style.SUCCESS(f"Updated {updated} municipalities, skipped {skipped}")
        )
