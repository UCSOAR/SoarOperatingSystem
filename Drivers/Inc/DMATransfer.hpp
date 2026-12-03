 /**
 ********************************************************************************
 * @file    DMATransfer.hpp
 * @author  Javier
 * @date    2026-01-10
 * @brief   Header for the DMA Transfer Driver.
 ********************************************************************************
 */

#ifndef CUBE_DMATRANSFER_HPP
#define CUBE_DMATRANSFER_HPP

/************************************
 * INCLUDES
 ************************************/
//#include "main.h"
#include "SystemDefines.hpp"
#include "CubeRTOS.hpp"    // FreeRTOS kernel API (CMSIS_V1/V2 agnostic)
#include <cstdint>
#include <type_traits>

/************************************
 * CLASS DEFINITIONS
 ************************************/
class DMAControl {
public:
    static constexpr uint16_t kMaxSyncDmaSize = 256U;

    static inline void ManageDCache(bool clean, void* addr, uint16_t size) {
        #if (defined(__DCACHE_PRESENT) && (__DCACHE_PRESENT == 1U)) || defined(STM32H7) || defined(STM32H743xx)
            if ((addr != nullptr) && (size > 0U) && ((SCB->CCR & SCB_CCR_DC_Msk) != 0U)) {
                const uintptr_t start = reinterpret_cast<uintptr_t>(addr);
                const uintptr_t aligned = start & ~static_cast<uintptr_t>(31U);
                const int32_t alignedSize = static_cast<int32_t>(((start - aligned) + size + 31U) & ~static_cast<uintptr_t>(31U));
                uint32_t* const alignedPtr = reinterpret_cast<uint32_t*>(aligned);
                if (clean) {
                    SCB_CleanDCache_by_Addr(alignedPtr, alignedSize);
                } else {
                    SCB_InvalidateDCache_by_Addr(alignedPtr, alignedSize);
                }
            }
        #else
            (void)clean;
            (void)addr;
            (void)size;
        #endif
    }

    static HAL_StatusTypeDef TransferSync(SPI_HandleTypeDef* handle, const uint8_t* txData, uint8_t* rxData, uint16_t size, uint32_t timeoutMs = 100U);
    static void OnSpiComplete(SPI_HandleTypeDef* handle, bool isError);
    template <typename HandleType>
    static HAL_StatusTypeDef Transfer(HandleType* handle, uint16_t devAddr, uint8_t* txData, uint8_t* rxData, uint16_t size) {
        if (handle == nullptr || size == 0U) {
            return HAL_ERROR;
        }

        // Cache management (32-byte line aligned)
        ManageDCache(true, txData, size);
        ManageDCache(false, rxData, size);

        // ===   SPI Logic   ===
        if constexpr (std::is_same_v<HandleType, SPI_HandleTypeDef>) {
            if (txData != nullptr && rxData != nullptr) {
                return HAL_SPI_TransmitReceive_DMA(handle, txData, rxData, size);
            }
            if (txData != nullptr) {
                return HAL_SPI_Transmit_DMA(handle, txData, size);
            }
            if (rxData != nullptr) {
                return HAL_SPI_Receive_DMA(handle, rxData, size);
            }
            return HAL_ERROR;
        }

        // ===   I2C Logic   ===
        if constexpr (std::is_same_v<HandleType, I2C_HandleTypeDef>) {
            
            // Transmit
            if (txData != nullptr && rxData == nullptr) {
                return HAL_I2C_Master_Transmit_DMA(handle, devAddr, txData, size);
            }
            
            // Receive
            else if (rxData != nullptr && txData == nullptr) {
                return HAL_I2C_Master_Receive_DMA(handle, devAddr, rxData, size);
            }
        }
            // ===   UART Logic   ===
        if constexpr (std::is_same_v<HandleType, UART_HandleTypeDef>) {
            // Transmit
            if (txData != nullptr && rxData == nullptr) {
                return HAL_UART_Transmit_DMA(handle, txData, size);
            }
            // Receive
            else if (rxData != nullptr && txData == nullptr) {
                return HAL_UART_Receive_DMA(handle, rxData, size);
            }
        }
        return HAL_ERROR;
    }
};

#endif /* CUBE_DMATRANSFER_HPP */
