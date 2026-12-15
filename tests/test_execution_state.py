import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from services.execution_state import (
    converter_reserva_em_execucao,
    execucao_cancelada,
    finalizar_execucao,
    liberar_reserva_execucao,
    reservar_execucao,
    registrar_execucao_em_andamento,
    solicitar_cancelamento,
    tem_execucao_em_andamento,
)


class ExecutionStateTests(unittest.TestCase):
    def test_only_one_simultaneous_reservation_succeeds(self):
        barrier = Barrier(2)

        def attempt_reservation():
            barrier.wait()
            return reservar_execucao()

        with ThreadPoolExecutor(max_workers=2) as executor:
            reservations = list(executor.map(lambda _index: attempt_reservation(), range(2)))

        successful = [reservation for reservation in reservations if reservation is not None]
        self.assertEqual(len(successful), 1)
        self.assertTrue(tem_execucao_em_andamento())
        liberar_reserva_execucao(successful[0])
        self.assertFalse(tem_execucao_em_andamento())

    def test_reservation_converts_to_running_execution(self):
        reservation = reservar_execucao()
        self.assertIsNotNone(reservation)

        converter_reserva_em_execucao(reservation, 987654322)

        self.assertTrue(tem_execucao_em_andamento())
        finalizar_execucao(987654322)
        self.assertFalse(tem_execucao_em_andamento())

    def test_tracks_running_cancellation_and_completion(self):
        id_execucao = 987654321
        finalizar_execucao(id_execucao)

        self.assertFalse(tem_execucao_em_andamento())
        self.assertFalse(execucao_cancelada(id_execucao))

        registrar_execucao_em_andamento(id_execucao)
        solicitar_cancelamento(id_execucao)

        self.assertTrue(tem_execucao_em_andamento())
        self.assertTrue(execucao_cancelada(id_execucao))

        finalizar_execucao(id_execucao)

        self.assertFalse(tem_execucao_em_andamento())
        self.assertFalse(execucao_cancelada(id_execucao))


if __name__ == "__main__":
    unittest.main()
