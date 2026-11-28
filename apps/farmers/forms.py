from django import forms

from .models import FarmerProfile, SoilRecord


class ProfileForm(forms.ModelForm):
    full_name = forms.CharField(max_length=150)

    class Meta:
        model = FarmerProfile
        fields = ["full_name", "phone", "location_name", "latitude", "longitude", "land_area_acres",
                  "preferred_crops", "soil_type", "soil_notes"]
        widgets = {"soil_notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["full_name"].initial = self.instance.user.full_name
        for f in self.fields.values():
            f.widget.attrs.setdefault("class", "form-select" if isinstance(f.widget, forms.Select) else "form-control")

    def clean(self):
        data = super().clean()
        if (data.get("latitude") is None) != (data.get("longitude") is None):
            raise forms.ValidationError("Provide both latitude and longitude, or leave both empty.")
        return data

    def save(self, commit=True):
        prof = super().save(commit=False)
        prof.user.full_name = self.cleaned_data["full_name"]
        if commit:
            prof.user.save(update_fields=["full_name"])
            prof.save()
        return prof


class SoilRecordForm(forms.ModelForm):
    class Meta:
        model = SoilRecord
        fields = ["label", "nitrogen", "phosphorus", "potassium", "ph", "organic_carbon", "soil_type", "tested_on", "notes"]
        widgets = {"tested_on": forms.DateInput(attrs={"type": "date"}), "notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.widget.attrs.setdefault("class", "form-select" if isinstance(f.widget, forms.Select) else "form-control")
