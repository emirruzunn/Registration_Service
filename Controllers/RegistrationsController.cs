using Microsoft.AspNetCore.Mvc;
using RegistrationService.Auth;
using RegistrationService.Dtos;
using RegistrationService.Exceptions;
using RegistrationService.Services;

namespace RegistrationService.Controllers;

// ProducesResponseType'lar Swagger / OpenAPI dokumaninda hata cevaplarinin da gorunmesi icin.
[ApiController]
[Route("registrations")]
[Produces("application/json")]
public class RegistrationsController : ControllerBase
{
    private readonly IRegistrationService _service;
    private readonly AuthSettings _auth;

    public RegistrationsController(IRegistrationService service, AuthSettings auth)
    {
        _service = service;
        _auth = auth;
    }

    /// POST /registrations -> 201 / 400 / 404 / 409 / 503
    [HttpPost]
    [Consumes("application/json")]
    [ProducesResponseType(typeof(RegistrationResponse), StatusCodes.Status201Created)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status400BadRequest)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status401Unauthorized)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status403Forbidden)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status404NotFound)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status409Conflict)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status503ServiceUnavailable)]
    public async Task<IActionResult> Create([FromBody] CreateRegistrationRequest request, CancellationToken ct)
    {
        if (!ModelState.IsValid)
            throw new BadRequestException("INVALID_INPUT", "userId and eventId must be positive integers.");
        Access.EnsureSelfOrAdmin(_auth, User, request.UserId, "Cannot register on behalf of another user.");
        var result = await _service.RegisterAsync(request, ct);
        return CreatedAtAction(nameof(GetById), new { id = result.RegistrationId }, result);
    }

    /// GET /registrations/{id}
    [HttpGet("{id:int}")]
    [ProducesResponseType(typeof(RegistrationResponse), StatusCodes.Status200OK)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status404NotFound)]
    public async Task<ActionResult<RegistrationResponse>> GetById(int id)
    {
        var registration = await _service.GetAsync(id);
        Access.EnsureSelfOrAdmin(_auth, User, registration.UserId, "Cannot view another user's registration.");
        return Ok(registration);
    }

    /// GET /registrations?userId=42  veya  ?eventId=31  veya  ?userId=42&eventId=31
    [HttpGet]
    [ProducesResponseType(typeof(List<RegistrationResponse>), StatusCodes.Status200OK)]
    public async Task<ActionResult<List<RegistrationResponse>>> List([FromQuery] int? userId, [FromQuery] int? eventId)
    {
        // Token kontrolu aciksa: normal kullanici sadece kendi kayitlarini listeler
        if (_auth.Enabled && !Access.IsAdmin(User) && (userId is null || userId != Access.UserId(User)))
            throw new ForbiddenException("FORBIDDEN", "Only your own registrations can be listed.");

        if (userId is not null && eventId is not null)
            return Ok(await _service.GetByUserAndEventAsync(userId.Value, eventId.Value));
        if (userId is not null) return Ok(await _service.GetByUserAsync(userId.Value));
        if (eventId is not null) return Ok(await _service.GetByEventAsync(eventId.Value));
        return Ok(await _service.GetAllAsync());
    }

    /// DELETE /registrations/{id}  (kaydi iptal eder)
    [HttpDelete("{id:int}")]
    [ProducesResponseType(typeof(RegistrationResponse), StatusCodes.Status200OK)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status404NotFound)]
    [ProducesResponseType(typeof(ErrorResponse), StatusCodes.Status409Conflict)]
    public async Task<ActionResult<RegistrationResponse>> Cancel(int id)
    {
        if (_auth.Enabled)
        {
            var registration = await _service.GetAsync(id);
            Access.EnsureSelfOrAdmin(_auth, User, registration.UserId, "Cannot cancel another user's registration.");
        }
        return Ok(await _service.CancelAsync(id));
    }
}
