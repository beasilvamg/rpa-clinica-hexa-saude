from threading import Lock


_execucoes_em_andamento: set[int] = set()
_execucoes_canceladas: set[int] = set()
_reserva_execucao: object | None = None
_estado_lock = Lock()


def tem_execucao_em_andamento() -> bool:
    with _estado_lock:
        return bool(_execucoes_em_andamento) or _reserva_execucao is not None


def reservar_execucao() -> object | None:
    """Reserva atomicamente o robô para uma única nova execução."""
    global _reserva_execucao
    with _estado_lock:
        if _execucoes_em_andamento or _reserva_execucao is not None:
            return None
        _reserva_execucao = object()
        return _reserva_execucao


def converter_reserva_em_execucao(reserva: object, IDExecucao: int) -> None:
    """Converte a reserva obtida pelo chamador no estado da execução criada."""
    global _reserva_execucao
    with _estado_lock:
        if reserva is not _reserva_execucao:
            raise RuntimeError("A reserva da execução não está mais ativa.")
        _execucoes_em_andamento.add(IDExecucao)
        _reserva_execucao = None


def liberar_reserva_execucao(reserva: object) -> None:
    global _reserva_execucao
    with _estado_lock:
        if reserva is _reserva_execucao:
            _reserva_execucao = None


def registrar_execucao_em_andamento(IDExecucao: int) -> None:
    with _estado_lock:
        _execucoes_em_andamento.add(IDExecucao)


def solicitar_cancelamento(IDExecucao: int) -> None:
    with _estado_lock:
        _execucoes_canceladas.add(IDExecucao)


def execucao_cancelada(IDExecucao: int) -> bool:
    with _estado_lock:
        return IDExecucao in _execucoes_canceladas


def finalizar_execucao(IDExecucao: int) -> None:
    with _estado_lock:
        _execucoes_em_andamento.discard(IDExecucao)
        _execucoes_canceladas.discard(IDExecucao)
