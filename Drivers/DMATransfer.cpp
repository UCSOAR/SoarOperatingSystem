/**
 ********************************************************************************
 * @file    DMATransfer.cpp
 * @author  Javier
 * @date    2026-12-03
 * @brief   Synchronous FreeRTOS SPI DMA transfer wrapper and HAL completion
 *          callbacks for STM32H743.
 ********************************************************************************
 */

#include "DMATransfer.hpp"
#include <algorithm>
#include <cstring>

namespace {

struct SpiDmaBus {
    alignas(32) uint8_t txBuf[DMAControl::kMaxSyncDmaSize];
    alignas(32) uint8_t rxBuf[DMAControl::kMaxSyncDmaSize];
    StaticSemaphore_t mutexBuf;
    SemaphoreHandle_t mutex;
    volatile TaskHandle_t waiter;
    volatile bool error;
};

constexpr int kMaxSpiBuses = 6;
SpiDmaBus gSpiBuses[kMaxSpiBuses] = {};

int SpiSlot(const SPI_TypeDef* inst) {
#ifdef SPI1
    if (inst == SPI1) return 0;
#endif
#ifdef SPI2
    if (inst == SPI2) return 1;
#endif
#ifdef SPI3
    if (inst == SPI3) return 2;
#endif
#ifdef SPI4
    if (inst == SPI4) return 3;
#endif
#ifdef SPI5
    if (inst == SPI5) return 4;
#endif
#ifdef SPI6
    if (inst == SPI6) return 5;
#endif
    return -1;
}

HAL_StatusTypeDef BlockingSpiFallback(SPI_HandleTypeDef* handle, const uint8_t* txData, uint8_t* rxData, uint16_t size, uint32_t timeoutMs) {
    if (txData != nullptr && rxData != nullptr) {
        return HAL_SPI_TransmitReceive(handle, const_cast<uint8_t*>(txData), rxData, size, timeoutMs);
    }
    if (txData != nullptr) {
        return HAL_SPI_Transmit(handle, const_cast<uint8_t*>(txData), size, timeoutMs);
    }
    if (rxData != nullptr) {
        return HAL_SPI_Receive(handle, rxData, size, timeoutMs);
    }
    return HAL_ERROR;
}

} // namespace

HAL_StatusTypeDef DMAControl::TransferSync(SPI_HandleTypeDef* handle, const uint8_t* txData, uint8_t* rxData, uint16_t size, uint32_t timeoutMs) {
    if (handle == nullptr || size == 0U || (txData == nullptr && rxData == nullptr)) {
        return HAL_ERROR;
    }

    const int slot = SpiSlot(handle->Instance);
    const bool schedulerRunning = (xTaskGetSchedulerState() == taskSCHEDULER_RUNNING);
    const bool missingTxDma = (txData != nullptr && handle->hdmatx == nullptr);
    const bool missingRxDma = (rxData != nullptr && handle->hdmarx == nullptr);

    if (slot < 0 || size > kMaxSyncDmaSize || !schedulerRunning || missingTxDma || missingRxDma) {
        return BlockingSpiFallback(handle, txData, rxData, size, timeoutMs);
    }

    SpiDmaBus& bus = gSpiBuses[slot];

    if (bus.mutex == nullptr) {
        taskENTER_CRITICAL();
        if (bus.mutex == nullptr) {
            bus.mutex = xSemaphoreCreateMutexStatic(&bus.mutexBuf);
        }
        taskEXIT_CRITICAL();
    }

    const TickType_t timeoutTicks = (timeoutMs == 0U) ? 0U : std::max<TickType_t>(1U, pdMS_TO_TICKS(timeoutMs));
    if (xSemaphoreTake(bus.mutex, timeoutTicks) != pdTRUE) {
        return HAL_BUSY;
    }

    if (txData != nullptr) {
        std::memcpy(bus.txBuf, txData, size);
        ManageDCache(true, bus.txBuf, size);
    }

    (void)xTaskNotifyStateClear(nullptr);
    bus.error = false;
    bus.waiter = xTaskGetCurrentTaskHandle();

    HAL_StatusTypeDef status = HAL_ERROR;
    if (txData != nullptr && rxData != nullptr) {
        status = HAL_SPI_TransmitReceive_DMA(handle, bus.txBuf, bus.rxBuf, size);
    } else if (txData != nullptr) {
        status = HAL_SPI_Transmit_DMA(handle, bus.txBuf, size);
    } else {
        status = HAL_SPI_Receive_DMA(handle, bus.rxBuf, size);
    }

    if (status != HAL_OK) {
        bus.waiter = nullptr;
        xSemaphoreGive(bus.mutex);
        return status;
    }

    const uint32_t notified = ulTaskNotifyTake(pdTRUE, timeoutTicks);
    if (notified == 0U) {
        taskENTER_CRITICAL();
        bus.waiter = nullptr;
        taskEXIT_CRITICAL();
        (void)HAL_SPI_Abort(handle);
        xSemaphoreGive(bus.mutex);
        return HAL_TIMEOUT;
    }

    if (rxData != nullptr) {
        ManageDCache(false, bus.rxBuf, size);
        std::memcpy(rxData, bus.rxBuf, size);
    }

    const bool hadError = bus.error;
    xSemaphoreGive(bus.mutex);
    return hadError ? HAL_ERROR : HAL_OK;
}

void DMAControl::OnSpiComplete(SPI_HandleTypeDef* handle, bool isError) {
    if (handle == nullptr) {
        return;
    }

    const int slot = SpiSlot(handle->Instance);
    if (slot < 0) {
        return;
    }

    SpiDmaBus& bus = gSpiBuses[slot];
    bus.error = isError;
    TaskHandle_t waiter = bus.waiter;
    bus.waiter = nullptr;

    if (waiter != nullptr) {
        BaseType_t woken = pdFALSE;
        vTaskNotifyGiveFromISR(waiter, &woken);
        portYIELD_FROM_ISR(woken);
    }
}

extern "C" {

void HAL_SPI_TxCpltCallback(SPI_HandleTypeDef* hspi) {
    DMAControl::OnSpiComplete(hspi, false);
}

void HAL_SPI_RxCpltCallback(SPI_HandleTypeDef* hspi) {
    DMAControl::OnSpiComplete(hspi, false);
}

void HAL_SPI_TxRxCpltCallback(SPI_HandleTypeDef* hspi) {
    DMAControl::OnSpiComplete(hspi, false);
}

void HAL_SPI_ErrorCallback(SPI_HandleTypeDef* hspi) {
    DMAControl::OnSpiComplete(hspi, true);
}

} // extern "C"
