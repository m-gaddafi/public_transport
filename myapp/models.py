from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
from datetime import timedelta


# Create your models here.
class User(AbstractUser):
    ROLE_CHOICES = (
        ('passenger', 'Passenger'),
        ('driver', 'Driver'),
        ('operator', 'Operator'),
        ('admin', 'Administrator'),
    )
    
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='passenger')
    phone = models.CharField(max_length=15, blank=True)
    address = models.TextField(blank=True)
    profile_picture = models.ImageField(upload_to='profiles/', null=True, blank=True)
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"
    
    def is_operator_or_admin(self):
        return self.role in ['operator', 'admin']
    
    def is_driver(self):
        return self.role == 'driver'
    
    class Meta:
        ordering = ['-date_joined']


class Route(models.Model):
    route_id = models.CharField(max_length=20, unique=True)
    origin = models.CharField(max_length=100)
    destination = models.CharField(max_length=100)
    fare = models.DecimalField(max_digits=10, decimal_places=2)
    distance_km = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    estimated_duration_minutes = models.IntegerField(default=60)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='created_routes')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.origin} → {self.destination} | UGX {self.fare}"
    
    def get_active_trips_today(self):
        today = timezone.now().date()
        return self.trips.filter(departure_time__date=today, status__in=['scheduled', 'loading'])
    
    class Meta:
        ordering = ['origin', 'destination']


class Driver(models.Model):
    driver_id = models.CharField(max_length=20, unique=True)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='driver_profile')
    license_number = models.CharField(max_length=50)
    experience_years = models.IntegerField(default=0)
    assigned_route = models.ForeignKey(Route, on_delete=models.SET_NULL, null=True, blank=True)
    is_available = models.BooleanField(default=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    
    def __str__(self):
        return f"Driver: {self.user.get_full_name() or self.user.username}"
    
    def get_trips_today(self):
        today = timezone.now().date()
        return self.trips.filter(departure_time__date=today)
    
    class Meta:
        ordering = ['driver_id']


class Trip(models.Model):
    STATUS_CHOICES = (
        ('scheduled', 'Scheduled'),
        ('loading', 'Loading'),
        ('almost_full', 'Almost Full'),
        ('departed', 'Departed'),
        ('in_transit', 'In Transit'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
        ('delayed', 'Delayed'),
    )
    
    trip_id = models.CharField(max_length=20, unique=True)
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name='trips')
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, related_name='trips')
    departure_time = models.DateTimeField()
    estimated_arrival_time = models.DateTimeField()
    actual_departure_time = models.DateTimeField(null=True, blank=True)
    actual_arrival_time = models.DateTimeField(null=True, blank=True)
    passenger_count = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    capacity = models.IntegerField(default=60, validators=[MinValueValidator(1)])
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='scheduled')
    vehicle_registration = models.CharField(max_length=20)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='created_trips')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"Trip {self.trip_id}: {self.route.origin} → {self.route.destination} at {self.departure_time}"
    
    def calculate_departure_time(self):
        """Calculate estimated departure time based on loading status"""
        if self.status == 'loading':
            # Estimate departure in 15-30 minutes based on passenger count
            remaining = self.capacity - self.passenger_count
            if remaining <= 10:
                return timezone.now() + timedelta(minutes=10)
            elif remaining <= 20:
                return timezone.now() + timedelta(minutes=20)
            else:
                return timezone.now() + timedelta(minutes=30)
        return self.departure_time
    
    def update_status(self, new_status):
        """Update trip status and record timestamps"""
        valid_transitions = {
            'scheduled': ['loading', 'cancelled'],
            'loading': ['almost_full', 'departed', 'cancelled'],
            'almost_full': ['departed', 'loading', 'cancelled'],
            'departed': ['in_transit', 'delayed'],
            'in_transit': ['completed', 'delayed'],
            'delayed': ['in_transit', 'completed'],
            'completed': [],
            'cancelled': [],
        }
        
        if new_status in valid_transitions.get(self.status, []):
            self.status = new_status
            
            if new_status == 'departed' and not self.actual_departure_time:
                self.actual_departure_time = timezone.now()
            elif new_status == 'completed' and not self.actual_arrival_time:
                self.actual_arrival_time = timezone.now()
                
            self.save()
            return True
        return False
    
    def get_available_seats(self):
        """BR2: Calculate available seats"""
        return max(0, self.capacity - self.passenger_count)
    
    def is_full(self):
        """BR2: Check if vehicle is full"""
        return self.passenger_count >= self.capacity
    
    def is_almost_full(self):
        """Check if vehicle is almost full (80% or more)"""
        return self.passenger_count >= (self.capacity * 0.8)
    
    def save(self, *args, **kwargs):
        """BR2: Validate passenger count doesn't exceed capacity"""
        if self.passenger_count > self.capacity:
            raise ValueError(f"Passenger count ({self.passenger_count}) cannot exceed capacity ({self.capacity})")
        
        # Update status based on passenger count
        if self.status in ['loading', 'scheduled']:
            if self.is_full():
                self.status = 'departed'
            elif self.is_almost_full():
                self.status = 'almost_full'
        
        # Calculate estimated arrival if not set
        if not self.estimated_arrival_time and self.departure_time:
            self.estimated_arrival_time = self.departure_time + timedelta(minutes=self.route.estimated_duration_minutes)
        
        super().save(*args, **kwargs)
    
    class Meta:
        ordering = ['-departure_time']


class PassengerBooking(models.Model):
    booking_id = models.CharField(max_length=20, unique=True)
    passenger = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bookings')
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name='bookings')
    seats = models.IntegerField(default=1, validators=[MinValueValidator(1)])
    total_fare = models.DecimalField(max_digits=10, decimal_places=2)
    booking_time = models.DateTimeField(auto_now_add=True)
    is_confirmed = models.BooleanField(default=True)
    
    def __str__(self):
        return f"Booking {self.booking_id} - {self.passenger.username}"
    
    def save(self, *args, **kwargs):
        # Calculate total fare
        if not self.total_fare:
            self.total_fare = self.trip.route.fare * self.seats
        
        # Check seat availability before saving
        if self.trip.get_available_seats() < self.seats:
            raise ValueError("Not enough seats available")
        
        super().save(*args, **kwargs)
        
        # Update trip passenger count
        self.trip.passenger_count += self.seats
        self.trip.save()
    
    class Meta:
        ordering = ['-booking_time']


class Notification(models.Model):
    NOTIFICATION_TYPES = (
        ('trip_update', 'Trip Update'),
        ('departure_alert', 'Departure Alert'),
        ('route_change', 'Route Change'),
        ('system', 'System Notification'),
    )
    
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(max_length=50, choices=NOTIFICATION_TYPES)
    is_read = models.BooleanField(default=False)
    related_trip = models.ForeignKey(Trip, on_delete=models.CASCADE, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"Notification for {self.recipient.username}: {self.title}"
    
    class Meta:
        ordering = ['-created_at']


class Report(models.Model):
    REPORT_TYPES = (
        ('daily_trips', 'Daily Trip Report'),
        ('route_demand', 'Route Demand Report'),
        ('driver_performance', 'Driver Performance'),
        ('revenue', 'Revenue Report'),
    )
    
    report_id = models.CharField(max_length=20, unique=True)
    report_type = models.CharField(max_length=50, choices=REPORT_TYPES)
    generated_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='generated_reports')
    date_from = models.DateField()
    date_to = models.DateField()
    data = models.JSONField(default=dict)
    file = models.FileField(upload_to='reports/', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.get_report_type_display()} - {self.date_from} to {self.date_to}"
    
    class Meta:
        ordering = ['-created_at']


class TripUpdate(models.Model):
    """Real-time trip updates for passengers"""
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name='updates')
    update_type = models.CharField(max_length=50)
    message = models.TextField()
    passenger_count = models.IntegerField(null=True)
    location = models.CharField(max_length=200, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"Update for {self.trip.trip_id} at {self.timestamp}"
    
    class Meta:
        ordering = ['-timestamp']