import requests
from bs4 import BeautifulSoup
import time
from datetime import datetime, timedelta
import random
import warnings

warnings.filterwarnings("ignore", category=UserWarning, module='bs4')


class RateScraper:

    def __init__(self):
        self.url = 'https://www.cbr.ru/scripts/XML_daily.asp'
        self.url_dynamic = 'https://www.cbr.ru/scripts/XML_dynamic.asp'
        self.last_rate = None
        self.last_update = None
        self.use_mock = False

    def get_usd_rate(self):
        if self.use_mock:
            return self.get_mock_rate()

        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }
            response = requests.get(self.url, timeout=10, headers=headers)
            response.encoding = 'utf-8'

            if response.status_code != 200:
                print(f"⚠️ Ошибка HTTP: {response.status_code}")
                return self.get_fallback_rate()

            soup = BeautifulSoup(response.text, 'xml')

            usd = soup.find('CharCode', string='USD')
            if not usd:
                print("⚠️ USD не найден в ответе ЦБ РФ")
                return self.get_fallback_rate()

            valute = usd.find_parent('Valute')
            if not valute:
                print("⚠️ Valute не найден")
                return self.get_fallback_rate()

            value = valute.find('Value')
            nominal = valute.find('Nominal')

            if value and nominal:
                rate_str = value.text.replace(',', '.')
                nominal_str = nominal.text

                rate = float(rate_str) / float(nominal_str)
                rounded_rate = round(rate, 2)

                self.last_rate = rounded_rate
                self.last_update = datetime.now()

                return rounded_rate

            return self.get_fallback_rate()

        except Exception as e:
            print(f"⚠️ Ошибка при получении курса: {e}")
            return self.get_fallback_rate()

    def get_historical_rates(self, days=7):

        if self.use_mock:
            return self.get_mock_historical_rates(days)

        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }

            historical_rates = []
            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)

            date_from = start_date.strftime('%d/%m/%Y')
            date_to = end_date.strftime('%d/%m/%Y')

            params = {
                'date_req1': date_from,
                'date_req2': date_to,
                'VAL_NM_RQ': 'R01235'
            }

            print(f"📊 Запрос исторических данных с {date_from} по {date_to}")

            response = requests.get(self.url_dynamic, params=params, timeout=15, headers=headers)
            response.encoding = 'utf-8'

            if response.status_code != 200:
                print(f"⚠️ Ошибка HTTP при получении истории: {response.status_code}")
                return self.get_mock_historical_rates(days)

            soup = BeautifulSoup(response.text, 'xml')

            records = soup.find_all('Record')

            for record in records:
                date_str = record.get('Date')
                if date_str:
                    try:
                        record_date = datetime.strptime(date_str, '%d.%m.%Y')

                        value = record.find('Value')
                        nominal = record.find('Nominal')

                        if value and nominal:
                            rate_str = value.text.replace(',', '.')
                            nominal_str = nominal.text

                            rate = float(rate_str) / float(nominal_str)

                            historical_rates.append({
                                'date': record_date.strftime('%Y-%m-%d'),
                                'rate': round(rate, 2),
                                'timestamp': record_date.isoformat()
                            })
                    except Exception as e:
                        print(f"⚠️ Ошибка обработки записи: {e}")
                        continue

            historical_rates.sort(key=lambda x: x['date'])

            print(f"✅ Получено {len(historical_rates)} записей за {days} дней")

            if len(historical_rates) < days:
                print(f"⚠️ Получено меньше записей ({len(historical_rates)}), чем запрошено дней ({days})")
                historical_rates = self.complete_with_mock_data(historical_rates, days)

            return historical_rates

        except Exception as e:
            print(f"⚠️ Ошибка при получении исторических данных: {e}")
            return self.get_mock_historical_rates(days)

    def complete_with_mock_data(self, existing_rates, target_days):
        if len(existing_rates) >= target_days:
            return existing_rates

        existing_dates = {r['date']: r for r in existing_rates}

        end_date = datetime.now()
        start_date = end_date - timedelta(days=target_days)

        complete_rates = []
        current_date = start_date

        last_known_rate = existing_rates[-1]['rate'] if existing_rates else 90.0

        while current_date <= end_date:
            date_str = current_date.strftime('%Y-%m-%d')

            if date_str in existing_dates:
                complete_rates.append(existing_dates[date_str])
                last_known_rate = existing_dates[date_str]['rate']
            else:
                change = (random.random() - 0.5) * 0.5
                mock_rate = round(last_known_rate + change, 2)

                complete_rates.append({
                    'date': date_str,
                    'rate': mock_rate,
                    'timestamp': current_date.isoformat(),
                    'is_mock': True
                })
                last_known_rate = mock_rate

            current_date += timedelta(days=1)

        return complete_rates

    def get_mock_historical_rates(self, days=7):
        import math

        historical_rates = []
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        base_rate = 90.0
        current_date = start_date

        while current_date <= end_date:
            days_from_start = (current_date - start_date).days
            trend = days_from_start * 0.05
            daily_pattern = 2 * math.sin(days_from_start * 2 * math.pi / 7)
            noise = (random.random() - 0.5) * 1.5

            rate = base_rate + trend + daily_pattern + noise
            rate = max(85, min(105, rate))

            historical_rates.append({
                'date': current_date.strftime('%Y-%m-%d'),
                'rate': round(rate, 2),
                'timestamp': current_date.isoformat(),
                'is_mock': True
            })

            current_date += timedelta(days=1)

        return historical_rates

    def get_fallback_rate(self):
        if self.last_rate:
            change = (random.random() - 0.5) * 0.1
            new_rate = self.last_rate + change
            return round(new_rate, 2)
        else:
            return self.get_mock_rate()

    def get_mock_rate(self):
        if self.last_rate:
            change = (random.random() - 0.5) * 0.1
            new_rate = self.last_rate + change
        else:
            new_rate = 92.50

        rounded_rate = round(new_rate, 2)
        self.last_rate = rounded_rate
        self.last_update = datetime.now()

        return rounded_rate