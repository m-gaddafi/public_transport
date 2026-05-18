from django.shortcuts import render

# Create your views here.
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, authenticate, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Count, Avg, Sum, Q
from django.utils import timezone
from django.http import JsonResponse
from django.core.paginator import Paginator
from datetime import datetime, timedelta
from .models import User, Route, Trip, Driver, Notification, Report, PassengerBooking, TripUpdate
from .forms import UserRegistrationForm, RouteForm, TripForm, DriverStatusForm, BookingForm, ReportForm
from .decorators import role_required, role_required_multi
from .utils import send_real_time_notification, generate_trip_report

# ========== AUTHENTICATION VIEWS ==========

def register_view(request):
    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Registration successful! Welcome aboard.')
            
            if user.role == 'passenger':
                return redirect('passenger_dashboard')
            elif user.role == 'driver':
                return redirect('driver_dashboard')
            elif user.role == 'operator':
                return redirect('operator_dashboard')
            else:
                return redirect('home')
    else:
        form = UserRegistrationForm()
    
    return render(request, 'register.html', {'form': form})


def login_view(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            login(request, user)
            messages.success(request, f'Welcome back, {user.username}!')
            
            if user.role == 'passenger':
                return redirect('passenger_dashboard')
            elif user.role == 'driver':
                return redirect('driver_dashboard')
            elif user.role in ['operator', 'admin']:
                return redirect('operator_dashboard')
            else:
                return redirect('home')
        else:
            messages.error(request, 'Invalid username or password.')
    
    return render(request, 'login.html')


def logout_view(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('home')


# ========== PUBLIC VIEWS ==========

def home_view(request):
    """Home page with route listings"""
    routes = Route.objects.filter(is_active=True)[:10]
    today_trips = Trip.objects.filter(
        departure_time__date=timezone.now().date(),
        status__in=['scheduled', 'loading', 'almost_full']
    ).select_related('route', 'driver__user')[:5]
    
    context = {
        'routes': routes,
        'today_trips': today_trips,
    }
    return render(request, 'home.html', context)


def route_list_view(request):
    """Display all available routes"""
    origin = request.GET.get('origin', '')
    destination = request.GET.get('destination', '')
    
    routes = Route.objects.filter(is_active=True)
    
    if origin:
        routes = routes.filter(origin__icontains=origin)
    if destination:
        routes = routes.filter(destination__icontains=destination)
    
    paginator = Paginator(routes, 10)
    page_number = request.GET.get('page')
    routes_page = paginator.get_page(page_number)
    
    return render(request, 'passenger/routes.html', {'routes': routes_page})


def trip_detail_view(request, trip_id):
    """View trip details"""
    trip = get_object_or_404(Trip, trip_id=trip_id)
    updates = trip.updates.all()[:20]
    
    return render(request, 'passenger/trip_detail.html', {
        'trip': trip,
        'updates': updates,
        'available_seats': trip.get_available_seats()
    })


# ========== PASSENGER VIEWS ==========

@login_required
@role_required('passenger')
def passenger_dashboard(request):
    """Passenger dashboard with personalized info"""
    user = request.user
    upcoming_bookings = PassengerBooking.objects.filter(
        passenger=user,
        trip__departure_time__gte=timezone.now(),
        is_confirmed=True
    ).select_related('trip', 'trip__route')[:5]
    
    notifications = user.notifications.filter(is_read=False)[:5]
    
    # Get recent trips that are departing soon
    upcoming_trips = Trip.objects.filter(
        departure_time__gte=timezone.now(),
        departure_time__lte=timezone.now() + timedelta(hours=24),
        status__in=['scheduled', 'loading', 'almost_full']
    ).select_related('route', 'driver__user')[:10]
    
    context = {
        'upcoming_bookings': upcoming_bookings,
        'notifications': notifications,
        'upcoming_trips': upcoming_trips,
        'unread_count': user.notifications.filter(is_read=False).count()
    }
    return render(request, 'passenger/dashboard.html', context)


@login_required
@role_required('passenger')
def book_trip_view(request, trip_id):
    """Book a trip"""
    trip = get_object_or_404(Trip, trip_id=trip_id)
    
    if trip.status in ['departed', 'in_transit', 'completed']:
        messages.error(request, 'This trip has already departed and cannot be booked.')
        return redirect('trip_detail', trip_id=trip_id)
    
    if request.method == 'POST':
        form = BookingForm(request.POST)
        if form.is_valid():
            try:
                booking = PassengerBooking(
                    booking_id=f"BK{timezone.now().strftime('%Y%m%d%H%M%S')}",
                    passenger=request.user,
                    trip=trip,
                    seats=form.cleaned_data['seats']
                )
                booking.save()
                
                # Create notification
                Notification.objects.create(
                    recipient=request.user,
                    title="Booking Confirmed",
                    message=f"You have successfully booked {booking.seats} seat(s) for trip {trip.trip_id} from {trip.route.origin} to {trip.route.destination}.",
                    notification_type='trip_update',
                    related_trip=trip
                )
                
                messages.success(request, f'Successfully booked {booking.seats} seat(s)!')
                return redirect('passenger_dashboard')
            except ValueError as e:
                messages.error(request, str(e))
        else:
            messages.error(request, 'Invalid booking details.')
    else:
        form = BookingForm()
    
    return render(request, 'passenger/book_trip.html', {'form': form, 'trip': trip})


# ========== DRIVER VIEWS ==========

@login_required
@role_required('driver')
def driver_dashboard(request):
    """Driver dashboard for trip management"""
    driver = request.user.driver_profile
    today = timezone.now().date()
    
    today_trips = driver.trips.filter(departure_time__date=today)
    active_trip = today_trips.filter(status__in=['loading', 'almost_full', 'departed', 'in_transit']).first()
    upcoming_trips = today_trips.filter(status='scheduled')
    
    notifications = request.user.notifications.filter(is_read=False)[:5]
    
    context = {
        'driver': driver,
        'active_trip': active_trip,
        'upcoming_trips': upcoming_trips,
        'today_trips': today_trips,
        'notifications': notifications,
    }
    return render(request, 'driver/dashboard.html', context)


@login_required
@role_required('driver')
def update_trip_status(request, trip_id):
    """Update trip status and passenger count"""
    trip = get_object_or_404(Trip, trip_id=trip_id)
    
    # Security check - driver can only update their assigned trips
    if trip.driver.user != request.user:
        messages.error(request, 'You are not authorized to update this trip.')
        return redirect('driver_dashboard')
    
    if request.method == 'POST':
        form = DriverStatusForm(request.POST, instance=trip)
        if form.is_valid():
            old_status = trip.status
            old_count = trip.passenger_count
            trip = form.save()
            
            # Create trip update record
            TripUpdate.objects.create(
                trip=trip,
                update_type='status_update',
                message=f"Trip status updated from {old_status} to {trip.status}",
                passenger_count=trip.passenger_count
            )
            
            # Send notification to subscribed passengers
            for booking in trip.bookings.filter(is_confirmed=True):
                Notification.objects.create(
                    recipient=booking.passenger,
                    title=f"Trip {trip.trip_id} Update",
                    message=f"Trip from {trip.route.origin} to {trip.route.destination} is now {trip.get_status_display()}. Current passengers: {trip.passenger_count}",
                    notification_type='departure_alert',
                    related_trip=trip
                )
            
            messages.success(request, 'Trip status updated successfully!')
            
            # Activate real-time notifications
            send_real_time_notification(trip, trip.status)
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = DriverStatusForm(instance=trip)
    
    return render(request, 'driver/update_status.html', {'form': form, 'trip': trip})


@login_required
@role_required('driver')
def driver_trips(request):
    """View all trips for the driver"""
    driver = request.user.driver_profile
    trips = driver.trips.all().select_related('route')
    
    # Filter by status
    status_filter = request.GET.get('status', '')
    if status_filter:
        trips = trips.filter(status=status_filter)
    
    paginator = Paginator(trips, 20)
    page_number = request.GET.get('page')
    trips_page = paginator.get_page(page_number)
    
    return render(request, 'driver/my_trips.html', {'trips': trips_page})


# ========== OPERATOR VIEWS ==========

@login_required
@role_required_multi(['operator', 'admin'])
def operator_dashboard(request):
    """Operator dashboard with analytics"""
    today = timezone.now().date()
    today_trips = Trip.objects.filter(departure_time__date=today)
    
    # Statistics
    total_trips_today = today_trips.count()
    completed_trips = today_trips.filter(status='completed').count()
    active_trips = today_trips.filter(status__in=['loading', 'almost_full', 'departed', 'in_transit']).count()
    total_passengers = today_trips.aggregate(Sum('passenger_count'))['passenger_count__sum'] or 0
    
    # Revenue calculation
    total_revenue = 0
    for trip in today_trips:
        total_revenue += trip.passenger_count * float(trip.route.fare)
    
    # Recent trips
    recent_trips = today_trips.select_related('route', 'driver__user').order_by('-departure_time')[:10]
    
    # Active routes
    active_routes = Route.objects.filter(is_active=True).count()
    
    context = {
        'total_trips_today': total_trips_today,
        'completed_trips': completed_trips,
        'active_trips': active_trips,
        'total_passengers': total_passengers,
        'total_revenue': total_revenue,
        'recent_trips': recent_trips,
        'active_routes': active_routes,
    }
    
    # Add chart data
    context['status_distribution'] = today_trips.values('status').annotate(count=Count('id'))
    
    return render(request, 'operator/dashboard.html', context)


@login_required
@role_required_multi(['operator', 'admin'])
def manage_routes(request):
    """Manage transport routes"""
    routes = Route.objects.all().order_by('origin', 'destination')
    
    if request.method == 'POST':
        form = RouteForm(request.POST)
        if form.is_valid():
            route = form.save(commit=False)
            route.created_by = request.user
            route.save()
            messages.success(request, f'Route {route.route_id} created successfully!')
            return redirect('manage_routes')
    else:
        form = RouteForm()
    
    # Handle delete
    if request.GET.get('delete'):
        route_id = request.GET.get('delete')
        try:
            route = Route.objects.get(route_id=route_id)
            route.delete()
            messages.success(request, 'Route deleted successfully.')
        except Route.DoesNotExist:
            messages.error(request, 'Route not found.')
        return redirect('manage_routes')
    
    return render(request, 'operator/manage_routes.html', {
        'routes': routes,
        'form': form
    })


@login_required
@role_required_multi(['operator', 'admin'])
def manage_trips(request):
    """Manage trips and schedules"""
    trips = Trip.objects.all().select_related('route', 'driver__user').order_by('-departure_time')
    
    # Filtering
    date_filter = request.GET.get('date', '')
    status_filter = request.GET.get('status', '')
    