from flask import Flask, request, jsonify
from datetime import datetime, timedelta
import math
import random
import time
import threading
import sqlite3
import json

app = Flask(__name__)

# 数据库管理类
class SensorDatabase:
    def __init__(self, db_name='sensor_data.db'):
        self.db_name = db_name
        self.init_database()
    
    def init_database(self):
        """初始化数据库表"""
        conn = sqlite3.connect(self.db_name)
        cursor = conn.cursor()
        
        # 创建传感器数据表
        # id 自增主键
        # timestamp 记录时间
        # temperature 温度
        # humidity 湿度
        # co2 土壤湿度  
        # light_intensity 光照强度
        # mode 当前模式
        # custom_params 自定义参数(JSON格式)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS sensor_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME NOT NULL,
            temperature REAL NOT NULL,
            humidity REAL NOT NULL,
            co2 REAL NOT NULL,
            light_intensity INTEGER NOT NULL,
            mode TEXT NOT NULL,
            custom_params TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        
        # 创建模式变更记录表
        # id 自增主键
        # timestamp 变更时间
        # old_mode 旧模式
        # new_mode 新模式
        # custom_params 自定义参数(JSON格式)
        # description 变更描述
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS mode_changes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME NOT NULL,
            old_mode TEXT,
            new_mode TEXT NOT NULL,
            custom_params TEXT,
            description TEXT
        )
        ''')
        
        conn.commit()
        conn.close()
    
    def save_sensor_data(self, data):
        """保存传感器数据"""
        conn = sqlite3.connect(self.db_name)
        cursor = conn.cursor()
        
        cursor.execute('''
        INSERT INTO sensor_history 
        (timestamp, temperature, humidity, co2, light_intensity, mode, custom_params)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            data['timestamp'],
            data['temperature'],
            data['humidity'],
            data['co2'],
            data['light_intensity'],
            data['mode'],
            json.dumps(data.get('custom_params', {}))
        ))
        
        conn.commit()
        conn.close()
    
    def log_mode_change(self, old_mode, new_mode, custom_params=None, description=""):
        """记录模式变更"""
        conn = sqlite3.connect(self.db_name)
        cursor = conn.cursor()
        
        cursor.execute('''
        INSERT INTO mode_changes 
        (timestamp, old_mode, new_mode, custom_params, description)
        VALUES (?, ?, ?, ?, ?)
        ''', (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            old_mode,
            new_mode,
            json.dumps(custom_params or {}),
            description
        ))
        
        conn.commit()
        conn.close()
    
    def get_recent_data(self, hours=24, limit=1000):
        """获取最近N小时的数据"""
        conn = sqlite3.connect(self.db_name)
        cursor = conn.cursor()
        
        # 计算时间范围
        cutoff_time = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        
        cursor.execute('''
        SELECT * FROM sensor_history 
        WHERE timestamp >= ?
        ORDER BY timestamp
        LIMIT ?
        ''', (cutoff_time, limit))
        
        columns = [desc[0] for desc in cursor.description]
        rows = cursor.fetchall()
        
        # 转换为字典列表
        data = []
        for row in rows:
            row_dict = dict(zip(columns, row))
            # 解析JSON字段
            if row_dict.get('custom_params'):
                row_dict['custom_params'] = json.loads(row_dict['custom_params'])
            data.append(row_dict)
        
        conn.close()
        return data
    
    def get_recent_light_data(self, hours=24, limit=1000):
        """获取最近N小时的数据"""
        conn = sqlite3.connect(self.db_name)
        cursor = conn.cursor()
        
        # 计算时间范围
        cutoff_time = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        
        cursor.execute('''
        SELECT light_intensity,created_at FROM sensor_history 
        WHERE timestamp >= ?
        ORDER BY timestamp
        LIMIT ?
        ''', (cutoff_time, limit))
        
        columns = [desc[0] for desc in cursor.description]
        rows = cursor.fetchall()
        
        # 转换为字典列表
        data = []
        for row in rows:
            row_dict = dict(zip(columns, row))
            # 解析JSON字段
            if row_dict.get('custom_params'):
                row_dict['custom_params'] = json.loads(row_dict['custom_params'])
            data.append(row_dict)
        
        conn.close()
        return data
    
    def get_mode_changes(self, hours=24):
        """获取模式变更记录"""
        conn = sqlite3.connect(self.db_name)
        cursor = conn.cursor()
        
        cutoff_time = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        
        cursor.execute('''
        SELECT * FROM mode_changes 
        WHERE timestamp >= ?
        ORDER BY timestamp
        ''', (cutoff_time,))
        
        columns = [desc[0] for desc in cursor.description]
        rows = cursor.fetchall()
        
        changes = []
        for row in rows:
            row_dict = dict(zip(columns, row))
            # 解析JSON字段
            if row_dict.get('custom_params'):
                row_dict['custom_params'] = json.loads(row_dict['custom_params'])
            changes.append(row_dict)
        
        conn.close()
        return changes

# 初始化数据库
db = SensorDatabase()

# 全局状态存储
# mode: normal, high_temp, low_temp, high_humidity, low_co2, high_co2, 
#       disease_risk, night, custom
current_mode = "normal"
custom_values = {}

# 基础参数
BASE_VALUES = {
    "normal": {"temp": 25.0, "humidity": 60.0, "co2": 600.0, "light": 20000},
    "high_temp": {"temp": 40.0, "humidity": 50.0, "co2":700.0, "light": 40000},
    "low_temp": {"temp": 6.0, "humidity": 70.0, "co2":500.0, "light": 20000},
    "high_humidity": {"temp": 24.0, "humidity": 85.0, "co2": 600.0, "light": 20000},
    "low_humidity": {"temp": 24.0, "humidity": 19.0, "co2": 600.0, "light": 25000},
    "low_co2": {"temp":22.0, "humidity":60.0, "co2": 200.0, "light": 25000},
    "high_co2": {"temp":26.0, "humidity":65.0, "co2": 1500.0, "light": 30000},
    "strong_light": {"temp": 28.0, "humidity": 55.0, "co2": 700.0, "light": 40000},
    "weak_light": {"temp": 22.0, "humidity": 65.0, "co2": 600.0, "light": 8000},
    "night": {"temp": 18.0, "humidity": 75.0, "co2": 600.0,"light": 100},
    "high_temp_humidity":{"temp":28.0,"humidity":80.0,"co2":600.0,"light":20000},
    "low_temp_hight_humidity":{"temp":10.0,"humidity":85.0,"co2":600.0,"light":20000}
}

def get_daily_variation():
    """获取基于时间的自然波动"""
    now = datetime.now()
    hour = now.hour + now.minute / 60
    
    # 温度日变化：中午13点最高，凌晨4点最低
    temp_variation = 3.0 * math.sin((hour - 13) * math.pi / 12)
    
    # 湿度日变化：与温度大致负相关
    humidity_variation = -10.0 * math.sin((hour - 13) * math.pi / 12)
    
    # 光照：白天有，晚上基本无
    if 6 <= hour <= 18:
        light_variation = 20000 * math.sin((hour - 6) * math.pi / 12)
    else:
        light_variation = random.randint(0, 100)  # 夜晚微弱光照
    
    # CO2浓度变化 - 新增的扰动模式
    # 白天光合作用强，CO2被消耗；夜晚呼吸作用为主，CO2积累
    if 6 <= hour <= 18:  # 白天
        # 光合作用消耗CO2，中午消耗最多
        co2_variation = -50 * math.sin((hour - 12) * math.pi / 12)
    else:  # 夜晚
        # 呼吸作用产生CO2，积累效应
        co2_variation = 30 + 20 * math.sin((hour - 2) * math.pi / 12)
    
    return temp_variation, humidity_variation, light_variation, co2_variation

def get_current_sensor_data():
    """生成当前传感器数据"""
    # 获取基础值
    base = BASE_VALUES.get(current_mode, BASE_VALUES["normal"]).copy()
    print(f"当前模式: {current_mode}, 基础值: {base}")
      
    # 应用自定义值（如果存在）
    if "custom_temp" in custom_values:
        base["temp"] = custom_values["custom_temp"]
        print(f"应用自定义温度: {base['temp']}")
    if "custom_humidity" in custom_values:
        base["humidity"] = custom_values["custom_humidity"]
        print(f"应用自定义湿度: {base['humidity']}")
    if "custom_co2" in custom_values:
        base["co2"] = custom_values["custom_co2"]
        print(f"应用自定义土壤湿度: {base['co2']}")
    if "custom_light" in custom_values:
        base["light"] = custom_values["custom_light"]
        print(f"应用自定义光照强度: {base['light']}")
    # 添加自然波动
    temp_var, humidity_var, light_var, co2_var = get_daily_variation()
    
    # 计算最终值（添加小幅随机噪声）
    data = {
        "temperature": round(base["temp"] + temp_var + random.uniform(-0.3, 0.3), 1),
        "humidity": round(max(20, min(95, base["humidity"] + humidity_var + random.uniform(-2, 2))), 1),
        "co2": round(max(10, min(2000, base["co2"] + co2_var + random.uniform(-1, 1))), 1),
        "light_intensity": int(max(0, base["light"] + light_var + random.randint(-100, 100))),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        # "mode": current_mode
        "mode": ""
    }
    
    # 添加自定义参数记录
    if custom_values:
        data["custom_params"] = custom_values.copy()
    
    return data

def background_data_recorder():
    """后台线程，每分钟记录一次数据"""
    while True:
        try:
            data = get_current_sensor_data()
            db.save_sensor_data(data)
            print(f"后台记录: {data['timestamp']} - 温度: {data['temperature']}℃, 模式: {data['mode']}")
        except Exception as e:
            print(f"后台记录失败: {e}")
        
        # 每10分钟记录一次
        time.sleep(60*10)

# 启动后台线程
recorder_thread = threading.Thread(target=background_data_recorder, daemon=True)
recorder_thread.start()

@app.route('/')
def index():
    """根路径，返回服务器状态"""
    return jsonify({
        "server": "温室模拟数据服务器",
        "version": "2.0",
        "status": "运行中",
        "current_mode": current_mode,
        "supported_modes": list(BASE_VALUES.keys()),
        "endpoints": {
            "GET /api/sensor-data": "获取当前传感器数据",
            "POST /api/set-mode": "切换场景模式",
            "GET /api/history": "获取历史数据", 
            "GET /api/light_history": "获取历史数据", 
            "GET /api/mode-changes": "获取模式变更记录",
            "GET /api/stats": "获取统计信息"
        }
    })

@app.route('/api/sensor-data', methods=['GET'])
def get_sensor_data():
    """获取传感器数据接口，并记录到数据库"""
    try:
        data = get_current_sensor_data()
        
        # 记录到数据库
        db.save_sensor_data(data)
        
        return jsonify({
            "success": True,
            "message": "数据获取成功",
            "data": data
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"数据获取失败: {str(e)}"
        }), 500

@app.route('/api/set-mode', methods=['POST'])
def set_mode():
    """切换场景模式接口"""
    global current_mode, custom_values
    
    try:
        req_data = request.get_json()
        
        if not req_data or 'mode' not in req_data:
            return jsonify({
                "success": False,
                "message": "缺少mode参数"
            }), 400
        
        mode = req_data['mode']
        old_mode = current_mode
        
        # 记录模式变更
        description = f"用户请求切换模式"
        custom_params = {}
        
        if mode not in BASE_VALUES and mode != "custom":
            return jsonify({
                "success": False,
                "message": f"不支持的模式: {mode}",
                "supported_modes": list(BASE_VALUES.keys())
            }), 400
        
        # 更新模式
        current_mode = mode
        custom_values = {}
        
        # 处理自定义值
        if mode == "custom":
            for key in ['custom_temp', 'custom_humidity', 'custom_co2', 'custom_light']:
                if key in req_data:
                    custom_values[key] = float(req_data[key])
                    custom_params[key] = custom_values[key]
        
        # 记录模式变更
        db.log_mode_change(
            old_mode=old_mode,
            new_mode=mode,
            custom_params=custom_params if custom_params else None,
            description=description
        )
        
        # 立即记录一次数据
        data = get_current_sensor_data()
        db.save_sensor_data(data)
        
        return jsonify({
            "success": True,
            "message": f"已切换到 {mode} 模式",
            "data": data
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"切换失败: {str(e)}"
        }), 500

@app.route('/api/history', methods=['GET'])
def get_history():
    """获取历史数据"""
    try:
        # 获取查询参数
        hours = request.args.get('hours', default=72, type=int)
        limit = request.args.get('limit', default=1000, type=int)
        
        # 获取数据
        history_data = db.get_recent_data(hours=hours, limit=limit)
        
        return jsonify({
            "success": True,
            "count": len(history_data),
            "hours": hours,
            "data": history_data
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"查询失败: {str(e)}"
        }), 500

@app.route('/api/light_history', methods=['GET'])
def get_light_history():
    """获取历史数据"""
    try:
        # 获取查询参数
        hours = request.args.get('hours', default=12, type=int)
        limit = request.args.get('limit', default=1000, type=int)
        
        # 获取数据
        history_data = db.get_recent_light_data(hours=hours, limit=limit)
        
        return jsonify({
            "success": True,
            "count": len(history_data),
            "hours": hours,
            "data": history_data
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"查询失败: {str(e)}"
        }), 500

@app.route('/api/mode-changes', methods=['GET'])
def get_mode_changes():
    """获取模式变更记录"""
    try:
        hours = request.args.get('hours', default=24, type=int)
        changes = db.get_mode_changes(hours=hours)
        
        return jsonify({
            "success": True,
            "count": len(changes),
            "data": changes
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"查询失败: {str(e)}"
        }), 500

@app.route('/api/stats', methods=['GET'])
def get_stats():
    """获取统计信息"""
    try:
        hours = request.args.get('hours', default=24, type=int)
        data = db.get_recent_data(hours=hours, limit=10000)
        
        if not data:
            return jsonify({
                "success": True,
                "message": "暂无数据",
                "stats": {}
            })
        
        # 计算统计数据
        temps = [d['temperature'] for d in data]
        humidities = [d['humidity'] for d in data]
        co2s = [d['co2'] for d in data]
        
        stats = {
            "data_points": len(data),
            "time_range_hours": hours,
            "temperature": {
                "avg": round(sum(temps) / len(temps), 1),
                "max": max(temps),
                "min": min(temps),
                "current": data[-1]['temperature'] if data else 0
            },
            "humidity": {
                "avg": round(sum(humidities) / len(humidities), 1),
                "max": max(humidities),
                "min": min(humidities),
                "current": data[-1]['humidity'] if data else 0
            },
            "co2": {
                "avg": round(sum(co2s) / len(co2s), 1),
                "max": max(co2s),
                "min": min(co2s),
                "current": data[-1]['co2'] if data else 0
            },
            "mode_changes": len(db.get_mode_changes(hours=hours))
        }
        
        return jsonify({
            "success": True,
            "stats": stats
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"统计失败: {str(e)}"
        }), 500

@app.route('/api/reset', methods=['POST'])
def reset_data():
    """重置数据库（仅用于测试）"""
    try:
        # 删除所有数据
        conn = sqlite3.connect('sensor_data.db')
        cursor = conn.cursor()
        cursor.execute('DELETE FROM sensor_history')
        cursor.execute('DELETE FROM mode_changes')
        conn.commit()
        conn.close()
        
        return jsonify({
            "success": True,
            "message": "数据已重置"
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"重置失败: {str(e)}"
        }), 500

if __name__ == '__main__':
    print("启动温室模拟数据服务器 v2.0...")
    print("支持的模式:", list(BASE_VALUES.keys()))
    print("API端点:")
    print("  GET  /api/sensor-data - 获取当前数据")
    print("  POST /api/set-mode - 切换模式")
    print("  GET  /api/history - 获取历史数据")
    print("  GET  /api/light_history - 获取历史数据")
    print("  GET  /api/mode-changes - 获取模式变更记录")
    print("  GET  /api/stats - 获取统计数据")
    print("后台数据记录线程已启动...")
    
    app.run(host='0.0.0.0', port=5000, debug=False)