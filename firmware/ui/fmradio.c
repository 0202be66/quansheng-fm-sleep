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
    // Scale covers 64.0..108.0 MHz across x = 4..123
    for (uint8_t x = 4; x <= 123; x++) {
        uint8_t pat = 0x20;
        if (((x - 4) & 3u) == 0)
            pat |= 0x38;
        gFrameBuffer[4][x] = pat;
    }
    static const uint8_t majorTicks[] = {4, 36, 69, 96, 123};
    for (unsigned int i = 0; i < sizeof(majorTicks); i++)
        gFrameBuffer[4][majorTicks[i]] |= 0x3C;

    if (freq < 640)
        freq = 640;
    else if (freq > 1080)
        freq = 1080;
    const uint8_t pos = (uint8_t)(4 + (((uint32_t)(freq - 640) * 119u) + 220u) / 440u);
    gFrameBuffer[4][pos - 1] |= 0x03;
    gFrameBuffer[4][pos]     |= 0x7F;
    gFrameBuffer[4][pos + 1] |= 0x03;

    GUI_DisplaySmallest("64",  2,   41, false, true);
    GUI_DisplaySmallest("76",  33,  41, false, true);
    GUI_DisplaySmallest("88",  66,  41, false, true);
    GUI_DisplaySmallest("98",  93,  41, false, true);
    GUI_DisplaySmallest("108", 114, 41, false, true);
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
        sprintf(String, gFmSleepDeep ? "SL %um" : "FM %um", (unsigned)gFmSleepMinutes);
        const uint8_t x = (uint8_t)(126 - (strlen(String) * 7));
        UI_PrintStringSmall(String, x, 0, 0);
        if (gFmSleepDeep)
            InvertPill((uint8_t)(x - 1), 126);
    } else {
        UI_PrintStringSmall("64-108M", 77, 0, 0);
    }

    // Line 1: Crisp 1 px divider rule at y = 8
    memset(gFrameBuffer[1], 0x01, 128);

    // Bottom status text prepared once for both normal and prompt screens
    memset(String, 0, sizeof(String));
    if (gFM_ScanState == FM_SCAN_OFF) {
        if (gEeprom.FM_IsMrMode) {
            sprintf(String, "MR(CH%02u)", gEeprom.FM_SelectedChannel + 1);
            pPrintStr = String;
        } else {
            pPrintStr = "VFO";
            for (unsigned int i = 0; i < 20; i++) {
                if (gEeprom.FM_FrequencyPlaying == gFM_Channels[i]) {
                    sprintf(String, "VFO(CH%02u)", i + 1);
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
    if (gFmSleepMinutes)
        GUI_DisplaySmallest(gFmSleepDeep ? "SLEEP" : "STBY", gFmSleepDeep ? 106 : 110, 50, false, true);
    else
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
        UI_DisplayFrequency(String, 18, 2, gInputBoxIndex == 0);
        UI_PrintStringSmall("MHz", 84, 0, 3);
        DrawDial(gEeprom.FM_FrequencyPlaying);
    }

    ST7565_BlitFullScreen();
}

#endif
