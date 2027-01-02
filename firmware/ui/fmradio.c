// Modified 2027-01-02: Retro-modern FM tuner UI with live analog dial & sleep badges.
/* Copyright 2023 Dual Tachyon
 * https://github.com/DualTachyon
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 *     Unless required by applicable law or agreed to in writing, software
 *     distributed under the License is distributed on an "AS IS" BASIS,
 *     WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 *     See the License for the specific language governing permissions and
 *     limitations under the License.
 */

#ifdef ENABLE_FMRADIO

#include <string.h>

#include "app/fm.h"
#include "chinese.h"
#include "driver/st7565.h"
#include "external/printf/printf.h"
#include "misc.h"
#include "settings.h"
#include "ui/fmradio.h"
#include "ui/helper.h"
#include "ui/inputbox.h"
#include "ui/ui.h"

static void InvertPill(uint8_t xStart, uint8_t xEnd)
{
    gFrameBuffer[0][xStart] ^= 0x7E;
    for (uint8_t x = xStart + 1; x < xEnd; x++)
        gFrameBuffer[0][x] ^= 0xFF;
    gFrameBuffer[0][xEnd] ^= 0x7E;
}

static void DrawDial(uint16_t freq)
{
    // One pixel per 100 kHz. Do not draw ticks outside the FM band.
    uint8_t *dial = gFrameBuffer[4];
    for (int i = 0; i <= 88; ++i) {
        int f = 640 + i * 5;
        int x = 64 + f - freq;
        if (x < 4 || x > 124)
            continue;
        dial[x] = i % 2 ? 0x60 : 0x78;
        if (i % 8 == 0 && x >= 6 && x <= 122) {
            char label[4];
            sprintf(label, "%d", 64 + i / 2);
            GUI_DisplaySmallest(label, x - (f >= 1000 ? 5 : 3), 41, false, true);
        }
    }
    for (int x = 4; x <= 124; ++x)
        dial[x] |= 0x40;
    dial[62] |= 1;
    dial[63] |= 3;
    dial[64] = 0xFF;
    dial[65] |= 3;
    dial[66] |= 1;
}

void UI_DisplayFM(void)
{
    char String[16] = {0};
    char *pPrintStr = String;

    UI_DisplayClear();

    // Line 0: Left rounded [FM] pill badge + Right sleep timer or band badge
    UI_PrintStringSmall("FM", 2, 0, 0);
    InvertPill(1, 17);

    if (gFmSleepMinutes) {
        sprintf(String, gFmSleepDeep ? "SLEEP %um" : "STBY %um", (unsigned)gFmSleepMinutes);
        const uint8_t x = (uint8_t)(126 - (strlen(String) * 7));
        UI_PrintStringSmall(String, x, 0, 0);
        if (gFmSleepDeep)
            InvertPill((uint8_t)(x - 1), 126);
    }

    // Line 1: Crisp 1 px divider rule at y = 8
    memset(gFrameBuffer[1], 0x01, 128);

    // Bottom status text prepared once for both normal and prompt screens
    memset(String, 0, sizeof(String));
    if (gFM_ScanState == FM_SCAN_OFF) {
        if (gEeprom.FM_IsMrMode) {
            sprintf(String, "MR %02u", gEeprom.FM_SelectedChannel + 1);
            pPrintStr = String;
        } else {
            pPrintStr = "VFO";
            for (unsigned int i = 0; i < 20; i++) {
                if (gEeprom.FM_FrequencyPlaying == gFM_Channels[i]) {
                    sprintf(String, "VFO %02u", i + 1);
                    pPrintStr = String;
                    break;
                }
            }
        }
    } else if (gFM_AutoScan) {
        sprintf(String, "A-SCAN(%u)", gFM_ChannelPosition + 1);
        pPrintStr = String;
    } else {
        pPrintStr = "M-SCAN";
    }

    UI_PrintStringSmall(pPrintStr, 2, 0, 6);
    if (!gFmSleepMinutes)
        GUI_DisplaySmallest("8:SLP", 106, 50, false, true);

    // Center hero area: Save/Delete/MR prompt OR big frequency + live analog dial
    if (gAskToSave || gAskToDelete || (gEeprom.FM_IsMrMode && gInputBoxIndex > 0)) {
        if (gAskToSave)
            pPrintStr = 存置问;
        else if (gAskToDelete)
            pPrintStr = 删除问;
        else
            pPrintStr = "MR";
        UI_PrintStringSmall(pPrintStr, 0, 127, 2);

        memset(String, 0, sizeof(String));
        if (gAskToSave || (gEeprom.FM_IsMrMode && gInputBoxIndex > 0))
            UI_GenerateChannelString(String, gFM_ChannelPosition);
        else
            sprintf(String, "CH-%02u", gEeprom.FM_SelectedChannel + 1);
        UI_PrintStringSmall(String, 0, 127, 4);
    } else {
        memset(String, 0, sizeof(String));
        if (gInputBoxIndex == 0) {
            sprintf(String, "%3d.%d", gEeprom.FM_FrequencyPlaying / 10, gEeprom.FM_FrequencyPlaying % 10);
        } else {
            const char *ascii = INPUTBOX_GetAscii();
            sprintf(String, "%.3s.%.1s", ascii, ascii + 3);
        }
        UI_DisplayFrequency(String, 22, 2, gInputBoxIndex == 0);
        UI_PrintStringSmall("MHz", String[0] == ' ' ? 78 : 84, 0, 3);
        DrawDial(gEeprom.FM_FrequencyPlaying);
    }

    ST7565_BlitFullScreen();
}

#endif
