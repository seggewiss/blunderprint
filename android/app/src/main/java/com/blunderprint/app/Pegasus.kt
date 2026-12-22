package com.blunderprint.app

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.BluetoothStatusCodes
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.util.UUID

/**
 * The DGT Pegasus over Bluetooth LE, on the phone. The Python core (blunderprint.mobile_eboard) decides what is
 * written to the board and what the screens show; this object only moves the bytes. It finds the board, connects,
 * runs the session the core gives, passes every notification to the core, and reports each connection state through
 * the core. Ported from the Phase 0 probe. Everything runs on the main thread.
 *
 * A move the board makes goes to [onMove]; the open board screen plays it, as a tap.
 */
@SuppressLint("MissingPermission") // each entry point checks hasPermission() before a BLE call
object Pegasus {
    /** A move the board made, in UCI. The open board screen plays it. */
    var onMove: ((String) -> Unit)? = null

    private val changeCount = MutableStateFlow(0)

    /** Counts the changes of the connection and of the board's position: the screens reload their lines then. */
    val changes: StateFlow<Int> = changeCount.asStateFlow()

    private val main = Handler(Looper.getMainLooper())
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val feed = Channel<ByteArray>(Channel.UNLIMITED)
    private var feedJob: Job? = null
    private var connectJob: Job? = null
    private var sessionJob: Job? = null
    private var batteryJob: Job? = null
    private var settleJob: Job? = null

    private var appContext: Context? = null
    private var session: EboardSession? = null
    private var gatt: BluetoothGatt? = null
    private var rx: BluetoothGattCharacteristic? = null
    private var writeType = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
    private val queue = ArrayDeque<ByteArray>()
    private var writing = false
    private var writes = 0
    private var scanning = false
    private var wanted = false          // the user wants the board: a lost connection is made again
    private var rememberedAddress = ""
    private var knownBefore = false     // the board was remembered before this connection
    private var address = ""
    private var name = ""
    private var dumped = false          // the board answered the position request on this connection
    private var announced = false       // "connected" was reported for this connection
    private var lastState = "off"       // the connection state last reported
    private var watching = false        // the Bluetooth on/off receiver is registered

    /**
     * Bluetooth switched off or on in the system: off stops the search and says so; on clears "Bluetooth is off"
     * and, when the user wanted the board, searches again.
     */
    private val bluetoothState = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.getIntExtra(BluetoothAdapter.EXTRA_STATE, BluetoothAdapter.ERROR)) {
                BluetoothAdapter.STATE_OFF -> if (wanted || scanning || gatt != null) {
                    val keep = wanted
                    disconnectQuietly()
                    wanted = keep
                    report("bluetooth_off")
                }
                BluetoothAdapter.STATE_ON -> when {
                    wanted -> connect(context)
                    lastState == "bluetooth_off" -> report("off")
                }
            }
        }
    }

    private const val SLOW_AFTER_MS = 10_000L
    private const val WRITE_WAIT_MS = 1_000L
    private const val RECONNECT_MS = 3_000L
    private const val LEDS_OFF_MS = 500L
    private const val DEFAULT_SETTLE_MS = 250L
    private const val HANDED_OFF = "on"

    /** The Bluetooth permissions this Android version asks for: scanning needs the location before Android 12. */
    fun permissions(): Array<String> =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
        } else {
            arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
        }

    /** Whether every permission of [permissions] is granted. */
    fun hasPermission(context: Context): Boolean =
        permissions().all { context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }

    /** The user didn't allow the Bluetooth permission: the board's line says so. */
    fun denied() {
        report("no_permission")
    }

    /** Connects to the board: searches for it (by name, or the address remembered), connects and runs the session. */
    fun connect(context: Context) {
        val app = context.applicationContext
        appContext = app
        watchBluetooth(app)
        if (!hasPermission(app)) {
            report("no_permission")
            return
        }
        val adapter = app.getSystemService(BluetoothManager::class.java)?.adapter
        if (adapter == null) {
            report("no_bluetooth")
            return
        }
        if (!adapter.isEnabled) {
            report("bluetooth_off")
            return
        }
        if (scanning || gatt != null || connectJob?.isActive == true) return
        wanted = true
        ensureFeed()
        connectJob = scope.launch {
            val settings = Core.eboardSettings()
            rememberedAddress = settings.address
            knownBefore = settings.known
            session = Core.eboardSession()
            startScan(adapter)
        }
    }

    private fun watchBluetooth(app: Context) {
        if (watching) return
        watching = true
        ContextCompat.registerReceiver(
            app, bluetoothState, IntentFilter(BluetoothAdapter.ACTION_STATE_CHANGED), ContextCompat.RECEIVER_NOT_EXPORTED,
        )
    }

    /** Bluetooth went off: the search and the connection stop at once (nothing can be written to the board). */
    private fun disconnectQuietly() {
        wanted = false
        connectJob?.cancel()
        stopScan()
        closeGatt(gatt)
    }

    /** Lets go of the board: its lights go off, the connection closes, and the app doesn't connect again by itself. */
    fun disconnect() {
        wanted = false
        connectJob?.cancel()
        stopScan()
        sessionJob?.cancel()
        batteryJob?.cancel()
        settleJob?.cancel()
        val target = gatt
        val ledsOff = session?.ledsOff.orEmpty()
        if (target == null || rx == null || ledsOff.isEmpty()) {
            closeGatt(target)
            report("off")
            return
        }
        write(ledsOff)
        scope.launch {
            delay(LEDS_OFF_MS)  // the lights-off command goes out first
            closeGatt(target)
            report("off")
        }
    }

    /** The Chess.com hand-off: lets go of the board, and the core keeps the hand-off in mind. Returns its banner. */
    suspend fun release(context: Context): EboardHandoff {
        disconnect()
        setHandedOff(context, true)
        return Core.eboardHandoff(true)
    }

    /** Takes the board back after Chess.com: the hand-off ends and the board connects again. */
    suspend fun takeBack(context: Context) {
        setHandedOff(context, false)
        Core.eboardHandoff(false)
        connect(context)
    }

    /** Whether the board was handed to Chess.com and not taken back. */
    fun handedOff(context: Context): Boolean = handoffPrefs(context).getBoolean(HANDED_OFF, false)

    /** At app start: connects to the board used before, unless it was handed to Chess.com. */
    suspend fun autoConnect(context: Context) {
        if (handedOff(context)) return
        if (Core.eboardStatus().known) connect(context)
    }

    /** Lights the squares of the core's command [hex] on the board. Nothing is sent for "". */
    fun lights(hex: String) {
        write(hex)
    }

    private fun setHandedOff(context: Context, on: Boolean) {
        handoffPrefs(context).edit().putBoolean(HANDED_OFF, on).apply()
    }

    private fun handoffPrefs(context: Context) = context.getSharedPreferences("handoff", Context.MODE_PRIVATE)

    private fun adapter(): BluetoothAdapter? = appContext?.getSystemService(BluetoothManager::class.java)?.adapter

    private fun startScan(adapter: BluetoothAdapter) {
        val scanner = adapter.bluetoothLeScanner
        if (scanner == null) {
            report("bluetooth_off")
            return
        }
        scanning = true
        report("searching")
        main.postDelayed(slowCheck, SLOW_AFTER_MS)
        scanner.startScan(
            null,
            ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(),
            scanCallback,
        )
    }

    private val slowCheck = Runnable {
        if (scanning) report("slow")
    }

    private fun stopScan() {
        if (!scanning) return
        scanning = false
        main.removeCallbacks(slowCheck)
        adapter()?.bluetoothLeScanner?.stopScan(scanCallback)
    }

    private val scanCallback = object : ScanCallback() {
        override fun onScanResult(callbackType: Int, result: ScanResult) {
            val device = result.device
            val label = result.scanRecord?.deviceName ?: device.name.orEmpty()
            val isBoard = label.uppercase().contains("PEGASUS") || device.address == rememberedAddress
            if (!isBoard) return
            main.post { foundBoard(device, label) }
        }

        override fun onScanFailed(errorCode: Int) {
            main.post {
                scanning = false
                wanted = false
                report("failed", detail = "scan error $errorCode")
            }
        }
    }

    private fun foundBoard(device: BluetoothDevice, label: String) {
        val context = appContext ?: return
        if (!scanning) return
        stopScan()
        address = device.address
        name = label.ifEmpty { "Pegasus" }
        dumped = false
        announced = false
        report("connecting", name)
        gatt = device.connectGatt(context, false, gattCallback, BluetoothDevice.TRANSPORT_LE)
    }

    private val gattCallback = object : BluetoothGattCallback() {
        override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
            main.post {
                if (newState == BluetoothProfile.STATE_CONNECTED && g === gatt) {
                    g.discoverServices()
                } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
                    if (g === gatt) lost() else g.close()
                }
            }
        }

        override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
            main.post {
                val s = session ?: return@post
                val board = g.getService(UUID.fromString(s.service))
                val rxChar = board?.getCharacteristic(UUID.fromString(s.rx))
                val tx = board?.getCharacteristic(UUID.fromString(s.tx))
                val cccd = tx?.getDescriptor(UUID.fromString(s.cccd))
                if (rxChar == null || tx == null || cccd == null) {
                    giveUp("failed", "no board service")
                    return@post
                }
                rx = rxChar
                writeType = if ((rxChar.properties and BluetoothGattCharacteristic.PROPERTY_WRITE) != 0) {
                    BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
                } else {
                    BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE
                }
                g.setCharacteristicNotification(tx, true)
                if (Build.VERSION.SDK_INT >= 33) {
                    g.writeDescriptor(cccd, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE)
                } else {
                    @Suppress("DEPRECATION")
                    cccd.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                    @Suppress("DEPRECATION")
                    g.writeDescriptor(cccd)
                }
            }
        }

        override fun onDescriptorWrite(g: BluetoothGatt, descriptor: BluetoothGattDescriptor, status: Int) {
            main.post {
                if (g === gatt) runSession()
            }
        }

        override fun onCharacteristicWrite(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) {
            main.post {
                writing = false
                next()
            }
        }

        override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray) {
            feed.trySend(value.copyOf())
        }

        @Suppress("DEPRECATION", "OVERRIDE_DEPRECATION")
        override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic) {
            // Android 12 and older: the value sits in the characteristic.
            c.value?.let { feed.trySend(it.copyOf()) }
        }
    }

    /**
     * The session the core gives: the key, a pause, the start commands, then the position request every
     * [EboardSession.dumpEveryMs] until the board answers. The battery is asked for every [EboardSession.batteryEveryS].
     */
    private fun runSession() {
        val s = session ?: return
        sessionJob?.cancel()
        batteryJob?.cancel()
        sessionJob = scope.launch {
            write(s.key)
            delay(s.afterKeyMs)
            s.start.forEach { write(it) }
            repeat(s.dumpTries) {
                if (!dumped) {
                    write(s.dump)
                    delay(s.dumpEveryMs)
                }
            }
            if (!dumped) giveUp("no_position")
        }
        batteryJob = scope.launch {
            while (true) {
                delay(s.batteryEveryS * 1000L)
                write(s.battery)
            }
        }
    }

    private fun ensureFeed() {
        if (feedJob?.isActive == true) return
        feedJob = scope.launch {
            for (bytes in feed) handleFeed(bytes)
        }
    }

    /** One notification: the core reads it, the lights it gives are written, and a settled board is read after a pause. */
    private suspend fun handleFeed(bytes: ByteArray) {
        val answer = Core.eboardFeed(bytesToHex(bytes))
        if (answer.dumped) dumped = true
        lights(answer.leds)
        if (dumped && !announced) {
            announced = true
            report("connected", name)
            if (!knownBefore) {
                knownBefore = true
                Core.eboardRemember(address, name)
            }
        }
        if (answer.settle) {
            settleJob?.cancel()
            settleJob = scope.launch {
                delay(session?.settleMs ?: DEFAULT_SETTLE_MS)
                detect()
            }
        }
        changeCount.value++
    }

    /** The board settled: the core reads the move (if any), and the lights it gives are written. */
    private suspend fun detect() {
        val answer = Core.eboardDetect()
        lights(answer.leds)
        if (answer.move.isNotEmpty()) onMove?.invoke(answer.move)
        changeCount.value++
    }

    /** Queues one command for the board. Nothing is queued while no board is connected. */
    private fun write(hex: String) {
        if (gatt == null || hex.isEmpty()) return
        queue.addLast(hexToBytes(hex))
        next()
    }

    /** One write at a time: Android drops a write sent while another is under way. */
    private fun next() {
        val g = gatt ?: return
        val c = rx ?: return
        val context = appContext ?: return
        if (writing || queue.isEmpty() || !hasPermission(context)) return
        val data = queue.removeFirst()
        val started = if (Build.VERSION.SDK_INT >= 33) {
            g.writeCharacteristic(c, data, writeType) == BluetoothStatusCodes.SUCCESS
        } else {
            @Suppress("DEPRECATION")
            run {
                c.writeType = writeType
                c.value = data
                g.writeCharacteristic(c)
            }
        }
        if (!started) {
            main.post { next() }  // this write failed: the next one goes
            return
        }
        writing = true
        val token = ++writes
        main.postDelayed({
            if (writing && writes == token) {  // no confirmation came: carry on
                writing = false
                next()
            }
        }, WRITE_WAIT_MS)
    }

    /** The board's connection dropped: it is searched for again, unless the user let go of it. */
    private fun lost() {
        closeGatt(gatt)
        if (!wanted) {
            report("off")
            return
        }
        report("lost", name)
        scope.launch {
            delay(RECONNECT_MS)
            appContext?.let { if (wanted) connect(it) }
        }
    }

    /** Ends the connection for good, with [state] reported (no further connecting by itself). */
    private fun giveUp(state: String, detail: String = "") {
        wanted = false
        closeGatt(gatt)
        report(state, name, detail)
    }

    /** Closes [target] when it is the one in use, and clears what went with it. */
    private fun closeGatt(target: BluetoothGatt?) {
        if (target == null) return
        target.disconnect()
        target.close()
        if (gatt !== target) return
        gatt = null
        rx = null
        queue.clear()
        writing = false
        dumped = false
        announced = false
        sessionJob?.cancel()
        batteryJob?.cancel()
        settleJob?.cancel()
    }

    /** Reports a connection state through the core, and tells the screens that the line may have changed. */
    private fun report(state: String, boardName: String = "", detail: String = "") {
        lastState = state
        scope.launch {
            Core.eboardConnection(state, boardName, detail)
            changeCount.value++
        }
    }
}

/** The bytes of a hex string such as "0a1b". */
private fun hexToBytes(hex: String): ByteArray =
    ByteArray(hex.length / 2) { hex.substring(2 * it, 2 * it + 2).toInt(16).toByte() }

/** The lowercase hex of [bytes], without spaces. */
private fun bytesToHex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
