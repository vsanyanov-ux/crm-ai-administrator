import unittest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock
from database import store, SQLiteStore
from services.reminder_service import (
    check_and_send_24h_reminders,
    check_and_send_2h_reminders,
    check_and_send_all_booking_reminders,
    get_booking_place_name,
    get_booking_address
)


class TestVisitReminders(unittest.TestCase):
    def setUp(self):
        self.test_store = SQLiteStore(':memory:')

    def test_get_booking_address_and_place_name(self):
        booking = {'tenant_id': 1}
        addr = get_booking_address(booking)
        self.assertTrue(len(addr) > 0)

        place = get_booking_place_name(booking)
        self.assertTrue(len(place) > 0)

    @patch('services.reminder_service.store')
    @patch('services.reminder_service.send_whatsapp_message')
    def test_24h_reminder_flow(self, mock_send_wa, mock_store):
        tomorrow = datetime.now() + timedelta(hours=24)
        mock_booking = {
            'id': 101,
            'client_name': 'Елена',
            'client_phone': '79991234567',
            'service_name': 'Ультразвуковая чистка',
            'booking_date': tomorrow.strftime('%Y-%m-%d'),
            'booking_time': tomorrow.strftime('%H:%M'),
            'status': 'confirmed',
            'reminder_sent_24h': 0,
            'reminder_sent_2h': 0,
            'tenant_id': 1
        }
        mock_store.get_all_bookings.return_value = [mock_booking]
        mock_store.get_user_by_id.return_value = {'salon_address': 'г. Ростов-на-Дону, ул. Горького, 130', 'full_name': 'Татьяна Гладкая'}

        count = check_and_send_24h_reminders()
        self.assertEqual(count, 1)
        mock_send_wa.assert_called_once()
        sent_text = mock_send_wa.call_args[0][1]
        self.assertIn('Елена', sent_text)
        self.assertIn('Ультразвуковая чистка', sent_text)
        self.assertIn('завтра', sent_text)
        mock_store.mark_booking_reminder_sent.assert_called_with(101, reminder_type='24h')

    @patch('services.reminder_service.store')
    @patch('services.reminder_service.send_whatsapp_message')
    def test_2h_reminder_flow(self, mock_send_wa, mock_store):
        in_two_hours = datetime.now() + timedelta(hours=2)
        mock_booking = {
            'id': 202,
            'client_name': 'Мария',
            'client_phone': '79998765432',
            'service_name': 'Пилинг BioRePeel',
            'booking_date': in_two_hours.strftime('%Y-%m-%d'),
            'booking_time': in_two_hours.strftime('%H:%M'),
            'status': 'confirmed',
            'reminder_sent_24h': 1,
            'reminder_sent_2h': 0,
            'tenant_id': 1
        }
        mock_store.get_all_bookings.return_value = [mock_booking]
        mock_store.get_user_by_id.return_value = {'salon_address': 'г. Ростов-на-Дону, ул. Горького, 130', 'full_name': 'Татьяна Гладкая'}

        count = check_and_send_2h_reminders()
        self.assertEqual(count, 1)
        mock_send_wa.assert_called_once()
        sent_text = mock_send_wa.call_args[0][1]
        self.assertIn('Мария', sent_text)
        self.assertIn('через 2 часа', sent_text)
        self.assertIn('Горького, 130', sent_text)
        mock_store.mark_booking_reminder_sent.assert_called_with(202, reminder_type='2h')

    @patch('services.reminder_service.check_and_send_24h_reminders', return_value=2)
    @patch('services.reminder_service.check_and_send_2h_reminders', return_value=1)
    def test_all_booking_reminders(self, mock_2h, mock_24h):
        res = check_and_send_all_booking_reminders()
        self.assertEqual(res['sent_24h'], 2)
        self.assertEqual(res['sent_2h'], 1)
        self.assertEqual(res['total'], 3)


if __name__ == '__main__':
    unittest.main()
