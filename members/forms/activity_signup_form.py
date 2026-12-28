from crispy_forms.bootstrap import FormActions
from crispy_forms.helper import FormHelper
from crispy_forms.layout import HTML, Div, Field, Fieldset, Layout, Submit
from django import forms
from django.core import signing
from django.utils.safestring import mark_safe

from members.models.activityparticipant import ActivityParticipant


class ActivitySignupForm(forms.Form):
    def __init__(self, *args, **kwargs):
        self.activity = kwargs.pop("activity")
        super(ActivitySignupForm, self).__init__(*args, **kwargs)
        self.partners = self.activity.partner_names()
        self.fields["partners_snapshot"].initial = signing.dumps(
            [self.activity.pk, self.partners], salt="activity-signup-partners"
        )
        if self.partners:
            self.fields["share_photos_with_partners"] = forms.ChoiceField(
                label="Må Coding Pirates dele billeder og videoer af den tilmeldte person med vores samarbejdspartner(e), som vi afholder aktiviteten sammen med?",
                choices=(("", "Vælg ja eller nej"), ("YES", "Ja"), ("NO", "Nej")),
                required=False,
            )
        self.helper = FormHelper()
        self.helper.form_method = "post"
        self.helper.form_action = ""
        self.helper.html5_required = True
        self.helper.layout = Layout(
            Div(
                Div(HTML("<h2>Tilmelding</h2>"), css_class="card-header"),
                Div(
                    Div(
                        Div(
                            HTML("""
                    <p class="lead">Du tilmelder nu <strong>{{person.name}}</strong> til aktiviteten {{activity.name}} på <strong>{{activity.department.name}}</strong>.
                    Aktiviteten finder sted fra {{ activity.start_date|date:"j. F"}} til {{ activity.end_date|date:"j. F"}} og det koster følgende at være med:</p>
                    <table border="4px">
                      <tr>
                        <th>Beskrivelse</th>
                        <th>Pris</th>
                      </tr>
                      <tr>
                        <td>{{ activity.name }}</td>
                        <td>{{ price | floatformat:2 }} kr.</td>
                      </tr>
                      {% if activity.is_eligable_for_membership and union.new_membership_model_activated_at is not None and union.new_membership_model_activated_at.date <= activity.start_date %}
                        <tr>
                          <td>Medlemskab af Coding Pirates {{ union.name }}</td>
                          <td>{% if membership %}Er allerede medlem{% else %}{{ union.membership_price_in_dkk | floatformat:2 }} kr.{% endif %}</td>
                        </tr>
                      {% endif %}
                      <tr>
                        <td><strong>I alt</strong></td>
                        <td><strong>{{ total_price }} kr.</strong></td>
                      </tr>
                    </table>
                    <p class="lead"><em>Tilmeldingen er kun gyldig når der er betalt!</em></p>
                    """),
                            css_class="col-md-12",
                        ),
                        css_class="row",
                    ),
                    Fieldset(
                        "Tilmeldingsoplysninger",
                        Div(
                            Div(
                                Field("note", aria_describedby="noteHelp"),
                                HTML(
                                    '<span class="noteHelp"><p>{{activity.instructions|linebreaksbr}}</p></span>'
                                ),
                                css_class="col-md-6",
                            ),
                            Div(
                                "photo_permission",
                                *(
                                    [
                                        Div(
                                            HTML(
                                                "<strong>Aktivitetens samarbejdspartnere:</strong>"
                                                "<ul>{% for partner in activity.partner_names %}<li>{{ partner }}</li>{% endfor %}</ul>"
                                            ),
                                            "share_photos_with_partners",
                                            HTML(
                                                "<small>Deling kræver, at der er givet tilladelse til billeder og videoer.</small>"
                                            ),
                                            css_id="partner-consent",
                                            css_class="border rounded bg-light p-3 mb-3",
                                        )
                                    ]
                                    if self.partners
                                    else []
                                ),
                                "partners_snapshot",
                                "read_conditions",
                                css_class="col-md-6",
                            ),
                            css_class="row",
                        ),
                        FormActions(
                            HTML(
                                '<span class="paymentHelp"><p>{% if activity.will_reserve %} Denne betaling vil kun blive reserveret på dit kort. Vi hæver den først endeligt d. 1/1 det år aktiviteten starter for at sikre, at {{ person.name }} er meldt korrekt ind i foreningen i kalenderåret.{% endif %}</p></span>'
                            ),
                            Div(
                                Submit(
                                    "submit",
                                    "Tilmeld{% if price > 0 %} og betal{% endif %}",
                                    css_class="button-success",
                                ),
                                HTML(
                                    "{% if invitation %}<a class='button-danger' href='{% url 'invitation_decline' invitation.decline_uuid invitation.id %}'>Afslå invitation</a>{% endif %}"
                                ),
                                style="display: flex; align-items: center;",
                            ),
                            HTML("<a href='{% url 'family_detail' %}'>Tilbage</a>"),
                        ),
                    ),
                    css_class="card-body",
                ),
                css_class="card",
            )
        )

    note = forms.CharField(
        label=mark_safe(
            "<span style='color:red'><b>Ekstra information:</b></span> Har den tilmeldte person nogle behov?"
        ),
        widget=forms.Textarea,
        required=False,
    )
    photo_permission = forms.ChoiceField(
        label="Må Coding Pirates tage og bruge billeder og videoer af den tilmeldte person på aktiviteten? (Billederne lægges typisk på vores hjemmeside og Facebook side)",
        initial="Choose",
        required=True,
        choices=(
            (
                "Choose",
                "Må Coding Pirates tage billeder af den tilmeldte person til aktiviteten?",
            ),
            (ActivityParticipant.PHOTO_OK, "Ja, det er OK"),
            (
                ActivityParticipant.PHOTO_NOTOK,
                "Nej, I må ikke fotografere den tilmeldte person",
            ),
        ),
    )
    partners_snapshot = forms.CharField(widget=forms.HiddenInput)
    read_conditions = forms.ChoiceField(
        label=mark_safe(
            "Har du <a target='_blank' href=https://codingpirates.dk/medlemsbetingelser/>læst</a> og accepterer du vores handelsbetingelser?"
        ),
        initial="NO",
        required=True,
        choices=(("YES", "Ja"), ("NO", "Nej")),
    )

    def clean(self):
        super().clean()
        read_conditions = self.cleaned_data.get("read_conditions")
        photo_permission = self.cleaned_data.get("photo_permission")

        snapshot = self.cleaned_data.get("partners_snapshot")
        if snapshot:
            try:
                displayed_partners = signing.loads(
                    snapshot, salt="activity-signup-partners"
                )
            except signing.BadSignature:
                displayed_partners = None
            if displayed_partners != [self.activity.pk, self.partners]:
                raise forms.ValidationError(
                    "Aktivitetens samarbejdspartnere er ændret. Genindlæs siden og tag stilling igen."
                )

        if read_conditions == "NO":
            self.add_error(
                "read_conditions",
                "For at gå til en Coding Pirates aktivitet skal du acceptere vores betingelser.",
            )

        if photo_permission == "Choose":
            self.add_error(
                "photo_permission", "Du skal vælge om vi må tage billeder eller ej."
            )

        if self.partners:
            if photo_permission == ActivityParticipant.PHOTO_NOTOK:
                self.cleaned_data["share_photos_with_partners"] = "NO"
            elif (
                photo_permission == ActivityParticipant.PHOTO_OK
                and not self.cleaned_data.get("share_photos_with_partners")
                and "share_photos_with_partners" not in self.errors
            ):
                self.add_error(
                    "share_photos_with_partners",
                    "Du skal vælge om billeder og videoer må deles med samarbejdspartnere.",
                )
