from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import User, Route, Trip, Driver, PassengerBooking

class UserRegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    phone = forms.CharField(max_length=15, required=True)
    role = forms.ChoiceField(choices=User.ROLE_CHOICES)
    
    class Meta:
        model = User
        fields = ['username', 'email', 'phone', 'password1', 'password2', 'role']
    
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.phone = self.cleaned_data['phone']
        if commit:
            user.save()
            # Create driver profile if role is driver
            if user.role == 'driver':
                Driver.objects.create(
                    user=user,
                    driver_id=f"DRV{user.id:05d}",
                    license_number=f"LIC{user.id:05d}"
                )
        return user


class RouteForm(forms.ModelForm):
    class Meta:
        model = Route
        fields = ['route_id', 'origin', 'destination', 'fare', 'distance_km', 'estimated_duration_minutes']
        widgets = {
            'fare': forms.NumberInput(attrs={'class': 'form-control'}),
            'distance_km': forms.NumberInput(attrs={'class': 'form-control'}),
            'estimated_duration_minutes': forms.NumberInput(attrs={'class': 'form-control'}),
        }
    
    def clean_route_id(self):
        route_id = self.cleaned_data.get('route_id')
        if Route.objects.filter(route_id=route_id).exists():
            raise forms.ValidationError("Route ID already exists")
        return route_id


class TripForm(forms.ModelForm):
    class Meta:
        model = Trip
        fields = ['trip_id', 'route', 'driver', 'departure_time', 'capacity', 'vehicle_registration', 'status']
        widgets = {
            'departure_time': forms.DateTimeInput(attrs={'type': 'datetime-local', 'class': 'form-control'}),
        }
    
    def clean_trip_id(self):
        trip_id = self.cleaned_data.get('trip_id')
        if Trip.objects.filter(trip_id=trip_id).exists():
            raise forms.ValidationError("Trip ID already exists")
        return trip_id


class DriverStatusForm(forms.ModelForm):
    class Meta:
        model = Trip
        fields = ['passenger_count', 'status']
        widgets = {
            'passenger_count': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'status': forms.Select(attrs={'class': 'form-control'}),
        }
    
    def clean_passenger_count(self):
        passenger_count = self.cleaned_data.get('passenger_count')
        if passenger_count and passenger_count < 0:
            raise forms.ValidationError("Passenger count cannot be negative")
        return passenger_count


class BookingForm(forms.ModelForm):
    class Meta:
        model = PassengerBooking
        fields = ['seats']
        widgets = {
            'seats': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
        }


class ReportForm(forms.Form):
    REPORT_CHOICES = [
        ('daily_trips', 'Daily Trips Report'),
        ('route_demand', 'Route Demand Report'),
        ('driver_performance', 'Driver Performance Report'),
    ]
    
    report_type = forms.ChoiceField(choices=REPORT_CHOICES)
    date_from = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    date_to = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))