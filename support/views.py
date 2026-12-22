import json

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render

from . import services


def support(request):
    """The support form. The modal on every page posts here with fetch (JSON); without JS it is a normal form."""
    if request.method == 'POST':
        is_json = request.content_type == 'application/json'
        if is_json:
            try:
                data = json.loads(request.body.decode('utf-8') or '{}')
            except (ValueError, UnicodeDecodeError):
                return JsonResponse({'error': 'Invalid JSON'}, status=400)
            if not isinstance(data, dict):
                return JsonResponse({'error': 'Invalid JSON'}, status=400)
        else:
            data = request.POST
        feedback, error, status = services.add_feedback(request, data)
        if is_json:
            if error:
                return JsonResponse({'error': error}, status=status)
            return JsonResponse({'ok': True})
        if error:
            messages.error(request, error)
        else:
            messages.success(request, 'Thank you! Your message was sent.')
        return redirect('support')
    return render(request, 'support/support.html')
