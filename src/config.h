#pragma once
// Thông số phần cứng lấy từ dự án fish-feeding (LCDWIKI ES3C28P)

// Màn hình ngang 320x240: 1 hoặc 3 (đổi được trong trang Cài đặt)
#define DEFAULT_ROTATION 1
#define LCD_INVERT true
#define LCD_RGB_ORDER false
#define LCD_SPI_FREQ 40000000
#define BACKLIGHT_LEVEL 200
#define TARGET_FPS 20

#define DEFAULT_VOLUME 60  // 0..100, 0 = tắt tiếng
#define QUIET_FROM 22      // giờ bắt đầu và kết thúc im lặng ban đêm
#define QUIET_TO 7

#define LINK_TIMEOUT_MS 15000  // quá lâu không có tin từ máy tính -> báo mất kết nối

#define PIN_LCD_CS 10
#define PIN_LCD_DC 46
#define PIN_LCD_MOSI 11
#define PIN_LCD_SCK 12
#define PIN_LCD_MISO 13
#define PIN_LCD_BL 45

#define PIN_TOUCH_SDA 16
#define PIN_TOUCH_SCL 15
#define PIN_TOUCH_RST 18
#define PIN_TOUCH_INT 17

#define PIN_AUDIO_EN 1  // mức thấp = bật ampli
#define PIN_I2S_MCLK 4
#define PIN_I2S_BCLK 5
#define PIN_I2S_LRCK 7
#define PIN_I2S_DOUT 8
#define PIN_I2S_DIN 6  // mic, qua ES8311

#define PIN_RGB_LED 42
#define PIN_BOOT_BUTTON 0
